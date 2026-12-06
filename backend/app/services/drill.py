"""演练缺档续办领域服务。

报告缺页时，先由值班员开出缺档回条，再交回补档，最后审计员凭回条接办：
回条记录缺口页、采用的批准编号和可观察读数，补档结果同步到待审清单，
全部缺页补齐并完成审计后才允许签收办结。

所有写操作在一个事务里同时更新演练、页面、批准、回条、审计和待审清单。
同一个回条、同一页、同一份内容重复提交时返回既有记录，不会产生第二份回条、
第二次审计或第二次办结；已经签收的演练和它采用的页面不会被补档重开。
"""
from __future__ import annotations

from datetime import datetime
import hashlib
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

DRILL = "drill"
PAGE = "drill_page"
APPROVAL = "drill_approval"
RECEIPT = "drill_receipt"
REVIEW = "drill_review"
AUDIT = "audit"

OPEN_RECEIPT_STATUSES = ("待补档", "待审计", "待签收")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    text = _text(value)
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            number = float(text)
        except ValueError:
            return None
        return int(number) if number.is_integer() else None


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _alias(payload: dict[str, Any], *keys: str) -> Any:
    """Read the first present alias, also looking under common wrappers."""
    if not isinstance(payload, dict):
        return None
    sources = [payload]
    for wrapper in ("values", "data", "payload", "body"):
        nested = payload.get(wrapper)
        if isinstance(nested, dict):
            sources.append(nested)
    for source in sources:
        for key in keys:
            if key in source and source[key] is not None:
                return source[key]
    return None


def _payload_dict(payload: Any, receipt_keys: tuple[str, ...]) -> dict[str, Any]:
    """Normalize a raw payload; a bare string is treated as a receipt reference."""
    if isinstance(payload, dict):
        return payload
    if payload is not None and _text(payload):
        return {receipt_keys[0]: payload}
    return {}


def _fingerprint(payload: dict[str, Any], *, report: str, page: int,
                 reading: int | None) -> str:
    value = _alias(payload, "内容指纹", "fingerprint", "content_hash", "哈希", "sha256")
    if _text(value):
        text = _text(value)
        return text if text.startswith("sha256:") else f"sha256:{text}"
    content = _alias(payload, "内容", "content", "正文", "page_content")
    if content is not None and _text(content):
        # 正文本身作为内容标识，不把来源、页号或读数混进摘要。
        return "sha256:" + hashlib.sha256(str(content).encode("utf-8")).hexdigest()
    # 只给出读数时，用报告、页号和读数拼成稳定的内容键，重传才会命中。
    basis = f"{report}|{page}|{reading if reading is not None else ''}"
    return "sha256:" + hashlib.sha256(basis.encode("utf-8")).hexdigest()


def _drill_label(drill: dict[str, Any]) -> str:
    return _text(drill.get("演练编号")) or _text(drill.get("报告编号")) or f"演练{drill.get('id')}"


def _report_code(drill: dict[str, Any]) -> str:
    return _text(drill.get("报告编号")) or _text(drill.get("演练编号"))


def _belongs(row: dict[str, Any], report: str) -> bool:
    return report in {_text(row.get("报告编号")), _text(row.get("演练编号"))}


def _pages_for(report: str, page: int | None = None) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(PAGE)
        if _belongs(row, report)
        and (page is None or _as_int(row.get("页号")) == page)
        and _text(row.get("状态")) != "已作废"
    ]


def _approvals_for(report: str, page: int, source: str | None = None) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(APPROVAL)
        if _belongs(row, report)
        and _as_int(row.get("页号")) == page
        and _text(row.get("状态")) == "已批准"
        and (source is None or _text(row.get("来源")) == source)
    ]


def _approval_covers(approval: dict[str, Any], reading: int) -> bool:
    lower = _as_int(approval.get("有效下限"))
    upper = _as_int(approval.get("有效上限"))
    if lower is not None and reading < lower:
        return False
    if upper is not None and reading > upper:
        return False
    return True


def _receipts_for(report: str, page: int | None = None) -> list[dict[str, Any]]:
    return [
        row for row in store.rows(RECEIPT)
        if _belongs(row, report)
        and (page is None or _as_int(row.get("页号")) == page)
        and _text(row.get("状态")) != "已作废"
    ]


def _receipt_number(report: str, page: int) -> str:
    existing = {_text(row.get("回条编号")) for row in store.rows(RECEIPT)}
    candidate = f"RCPT-{report}-{page}"
    if candidate not in existing:
        return candidate
    suffix = 2
    while f"{candidate}-{suffix}" in existing:
        suffix += 1
    return f"{candidate}-{suffix}"


def _adopt_candidate(report: str, page: int) -> dict[str, Any] | None:
    """本轮审计采用规则：签收之前最晚收到的有效批准补件。

    两个来源的读数可能不同，只要落在各自批准的有效范围内就都是有效补件。
    较早收到的补件保留为可独立回查的候选，只有当它是最晚一份时才被采用；
    签收前迟到的补件会取代先到的那份批准与读数。
    """
    candidates: list[dict[str, Any]] = []
    for row in _pages_for(report, page):
        approval = next(
            (item for item in _approvals_for(report, page, _text(row.get("来源")))
             if _text(item.get("批准编号")) == _text(row.get("批准编号"))),
            None,
        )
        reading = _as_int(row.get("读数"))
        if approval is None or reading is None:
            continue
        if not _approval_covers(approval, reading):
            continue
        candidates.append(row)
    if not candidates:
        return None
    return max(candidates, key=lambda row: (_text(row.get("收件时间")), int(row.get("id", 0))))


def _received_page_numbers(report: str) -> set[int]:
    return {
        page for row in _pages_for(report)
        if (page := _as_int(row.get("页号"))) is not None
    }


def _signed_review(receipt: dict[str, Any]) -> dict[str, Any] | None:
    """Read the already archived review row without rewriting it."""
    return next(
        (row for row in store.rows(REVIEW)
         if _text(row.get("回条编号")) == _text(receipt.get("回条编号"))),
        None,
    )


def _missing_pages(drill: dict[str, Any]) -> list[int]:
    total = _as_int(drill.get("应收页数")) or 0
    received = _received_page_numbers(_report_code(drill))
    return [page for page in range(1, total + 1) if page not in received]


def _sync_drill_gap(drill: dict[str, Any]) -> list[int]:
    report = _report_code(drill)
    missing = _missing_pages(drill)
    drill["已收页数"] = len(_received_page_numbers(report))
    drill["缺页"] = ",".join(str(page) for page in missing)
    drill["abnormal"] = bool(missing)
    drill["pending"] = _text(drill.get("status")) != "已签收"
    return missing


def _apply_adoption(report: str, page: int, adopted: dict[str, Any] | None) -> None:
    for row in _pages_for(report, page):
        row["采用"] = adopted is not None and int(row.get("id", 0)) == int(adopted.get("id", 0))


def _refresh_receipt(receipt: dict[str, Any]) -> dict[str, Any] | None:
    report = _text(receipt.get("报告编号"))
    page = _as_int(receipt.get("页号")) or 0
    adopted = _adopt_candidate(report, page)
    receipt["采用批准编号"] = _text(adopted.get("批准编号")) if adopted else ""
    receipt["采用读数"] = _as_int(adopted.get("读数")) if adopted else ""
    _apply_adoption(report, page, adopted)
    return adopted


def _audit_for(receipt: dict[str, Any]) -> dict[str, Any] | None:
    number = _text(receipt.get("审计编号"))
    if not number:
        return None
    return next(
        (row for row in store.rows(AUDIT) if _text(row.get("审计编号")) == number),
        None,
    )


def _refresh_audit_text(receipt: dict[str, Any], audit_row: dict[str, Any],
                        remark: str = "") -> None:
    page = _as_int(receipt.get("页号")) or 0
    adopted = _text(receipt.get("采用批准编号"))
    reading = _as_int(receipt.get("采用读数"))
    note = remark or "仅补齐缺页，未指定采用来源"
    audit_row["操作详情"] = (
        f"回条 {_text(receipt.get('回条编号'))} 核查 {_text(receipt.get('报告编号'))}"
        f" 第{page}页，采用批准 {adopted or '—'}，可观察读数 "
        f"{'' if reading is None else reading}；{note}"
    )


def _review_for(receipt: dict[str, Any]) -> dict[str, Any]:
    rows = store.rows(REVIEW)
    row = next(
        (item for item in rows if _text(item.get("回条编号")) == _text(receipt.get("回条编号"))),
        None,
    )
    if row is None:
        row = {
            "id": _next_id(rows),
            "清单编号": f"REV-{_text(receipt.get('回条编号'))}",
            "演练编号": _text(receipt.get("演练编号")),
            "报告编号": _text(receipt.get("报告编号")),
            "页号": receipt.get("页号"),
            "回条编号": _text(receipt.get("回条编号")),
            "采用批准编号": "",
            "采用读数": "",
            "状态": "待补档",
            "同步时间": _now(),
            "pending": True,
            "abnormal": True,
        }
        rows.append(row)
    return row


def _sync_review(receipt: dict[str, Any], status: str) -> dict[str, Any]:
    row = _review_for(receipt)
    row["采用批准编号"] = _text(receipt.get("采用批准编号"))
    row["采用读数"] = receipt.get("采用读数")
    row["状态"] = status
    row["同步时间"] = _now()
    row["pending"] = status != "已签收"
    row["abnormal"] = status == "待补档"
    return row


def _settle(report: str, drill: dict[str, Any], receipt: dict[str, Any]) -> str:
    """按缺口、审计进度刷新回条、待审清单和演练状态。"""
    missing = _missing_pages(drill)
    audit_row = _audit_for(receipt)
    if missing:
        status = "待补档"
        drill["status"] = "待补档"
    elif audit_row is None:
        status = "待审计"
        drill["status"] = "待审计"
    elif _text(audit_row.get("status")) == "已确认":
        status = "已签收"
        drill["status"] = "已签收"
    else:
        status = "待签收"
        drill["status"] = "待签收"
    receipt["状态"] = status
    receipt["pending"] = status != "已签收"
    receipt["abnormal"] = status == "待补档"
    _sync_review(receipt, status)
    _sync_drill_gap(drill)
    return status


def _find_receipt(receipt_ref: Any) -> dict[str, Any] | None:
    text = _text(receipt_ref)
    if not text:
        return None
    for row in store.rows(RECEIPT):
        if text in {_text(row.get("id")), _text(row.get("回条编号"))}:
            return row
    return None


def _receipts_of(report: str, receipt_ref: Any = None) -> list[dict[str, Any]]:
    receipts = _receipts_for(report)
    if receipt_ref:
        selected = _find_receipt(receipt_ref)
        if selected is None or not _belongs(selected, report):
            return []
        return [selected]
    return receipts


class DrillService(BaseModuleService):
    MODULE = DRILL
    ENTITY = "演练"
    OPERATION_TERM = "演练签收"
    ACTION_HOLD = None
    LIST_FIELDS = ["演练编号", "演练名称", "报告编号", "应收页数", "已收页数", "缺页", "值班员", "负责人", "附注"]
    REQUIRED_FIELDS = ["演练编号", "报告编号", "应收页数"]
    STATUS_ORDER = ["待补档", "待审计", "待签收", "已签收"]
    ACTION_RULES = {"开出回条": "待补档", "交回补档": "待补档", "审计接办": "待签收", "签收": "已签收"}
    ACTION_ORDER = ["开出回条", "交回补档", "审计接办", "签收"]
    # 补件内容、来源和读数由专用接口提交，内层动作列表只暴露流程节点。
    ACTIONS = ["开出回条", "交回补档", "审计接办", "签收"]
    NEGATIVE_ACTIONS: list[str] = []

    # ------------- 查询 -------------

    def find_drill(self, ref: Any) -> dict[str, Any] | None:
        text = _text(ref)
        if not text:
            return None
        for row in store.rows(DRILL):
            if text in {_text(row.get("id")), _text(row.get("演练编号")), _text(row.get("报告编号"))}:
                return row
        return None

    def report(self, ref: Any) -> dict[str, Any] | None:
        drill = self.find_drill(ref)
        if drill is None:
            return None
        report = _report_code(drill)
        receipts = _receipts_for(report)
        receipt_numbers = {_text(row.get("回条编号")) for row in receipts}
        audits = [
            row for row in store.rows(AUDIT)
            if _text(row.get("演练编号")) == _drill_label(drill)
            or _text(row.get("回条编号")) in receipt_numbers
        ]
        missing = _missing_pages(drill)
        return {
            "drill": drill,
            "report": report,
            "pages": _pages_for(report),
            "approvals": [row for row in store.rows(APPROVAL) if _belongs(row, report)],
            "receipts": receipts,
            "reviews": [row for row in store.rows(REVIEW) if _belongs(row, report)],
            "audits": audits,
            "received_pages": sorted(_received_page_numbers(report)),
            "missing_pages": missing,
            "complete": not missing,
            "adoptions": {
                str(page): next(
                    (row for row in _pages_for(report, page) if row.get("采用")), None
                )
                for page in range(1, (_as_int(drill.get("应收页数")) or 0) + 1)
            },
        }

    def receipt_view(self, receipt_ref: Any) -> dict[str, Any] | None:
        receipt = _find_receipt(receipt_ref)
        if receipt is None:
            return None
        report = _text(receipt.get("报告编号"))
        page = _as_int(receipt.get("页号"))
        candidates = _pages_for(report, page) if page is not None else []
        reviews = [
            row for row in store.rows(REVIEW)
            if _text(row.get("回条编号")) == _text(receipt.get("回条编号"))
        ]
        return {
            "receipt": receipt,
            "candidates": candidates,
            "adopted": next((row for row in candidates if row.get("采用")), None),
            "reviews": reviews,
            "audit": _audit_for(receipt),
        }

    def page_view(self, page_ref: Any) -> dict[str, Any] | None:
        text = _text(page_ref)
        if not text:
            return None
        return next(
            (row for row in store.rows(PAGE)
             if text in {_text(row.get("id")), _text(row.get("内容指纹"))}),
            None,
        )

    # ------------- 动作 -------------

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        aliases = {
            "开出回条": "开出回条", "缺档回条": "开出回条", "开具回条": "开出回条",
            "审计接办": "审计接办", "接办审计": "审计接办",
            "签收": "签收", "演练签收": "签收", "审计签收": "签收",
        }
        canonical = aliases.get(action)
        if canonical == "开出回条":
            result, message = self.open_receipts(entry_id)
            if result is None:
                return None, message
            return self.prepare_action_entry(result), message
        if canonical == "审计接办":
            result, message = self.accept_audit(entry_id)
            if result is None:
                return None, message
            return self.prepare_action_entry(result), message
        if canonical == "签收":
            result, message = self.signoff(entry_id)
            if result is None:
                return None, message
            return self.prepare_action_entry(result), message
        if action == "交回补档":
            return None, "交回补档需要提交页号、来源和读数，请使用补档接口"
        return None, f"动作「{action}」不属于{self.ENTITY}可执行范围"

    def prepare_action_entry(self, result: dict[str, Any]) -> dict[str, Any]:
        entry = dict(result.get("drill") or {})
        entry["result"] = result
        return entry

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        snapshot["drill_receipt_pending"] = sum(
            1 for row in store.rows(RECEIPT) if _text(row.get("状态")) != "已签收"
        )
        snapshot["drill_review_pending"] = sum(
            1 for row in store.rows(REVIEW) if _text(row.get("状态")) != "已签收"
        )
        return snapshot

    def open_receipts(self, ref: Any) -> tuple[dict[str, Any] | None, str]:
        with store.edit(DRILL, RECEIPT, REVIEW):
            drill = self.find_drill(ref)
            if drill is None:
                return None, f"演练 {ref} 不存在"
            report = _report_code(drill)
            if _text(drill.get("status")) == "已签收":
                return None, f"{_drill_label(drill)} 已签收，不因补档重开"
            missing = _sync_drill_gap(drill)
            if not missing:
                return {
                    "drill": drill,
                    "report": report,
                    "missing_pages": [],
                    "receipts": [],
                    "complete": True,
                }, f"{_drill_label(drill)} 无缺页，无需补档回条"
            receipts: list[dict[str, Any]] = []
            for page in missing:
                existing = next(
                    (row for row in _receipts_for(report, page)
                     if _text(row.get("状态")) in OPEN_RECEIPT_STATUSES),
                    None,
                )
                if existing is not None:
                    _refresh_receipt(existing)
                    receipts.append(existing)
                    continue
                receipt = {
                    "id": _next_id(store.rows(RECEIPT)),
                    "回条编号": _receipt_number(report, page),
                    "演练编号": _drill_label(drill),
                    "报告编号": report,
                    "页号": page,
                    "状态": "待补档",
                    "采用批准编号": "",
                    "采用读数": "",
                    "值班员": _text(drill.get("值班员")),
                    "开出时间": _now(),
                    "补档时间": "",
                    "签收时间": "",
                    "审计编号": "",
                    "pending": True,
                    "abnormal": True,
                }
                store.rows(RECEIPT).append(receipt)
                _sync_review(receipt, "待补档")
                receipts.append(receipt)
            drill["status"] = "待补档"
            _sync_drill_gap(drill)
            return {
                "drill": drill,
                "report": report,
                "missing_pages": missing,
                "receipts": receipts,
                "complete": False,
            }, f"已开出 {len(receipts)} 张补档回条，缺口为第 {','.join(map(str, missing))} 页"

    def submit_supplement(self, ref: Any, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        payload = payload if isinstance(payload, dict) else {}
        with store.edit(DRILL, PAGE, APPROVAL, RECEIPT, REVIEW, AUDIT):
            drill = self.find_drill(ref)
            if drill is None:
                return None, f"演练 {ref} 不存在"
            report = _report_code(drill)
            if _text(drill.get("status")) == "已签收":
                return None, f"{_drill_label(drill)} 已签收，不再接收补档"

            page = _as_int(_alias(payload, "页号", "page_number", "page"))
            source = _text(_alias(payload, "来源", "source", "来源方", "sender"))
            reading = _as_int(_alias(payload, "读数", "reading", "报告读数", "readout"))
            receipt_ref = _alias(payload, "回条编号", "receipt_id", "receipt")

            total = _as_int(drill.get("应收页数")) or 0
            if page is None or page < 1 or (total and page > total):
                return None, "页号不在本次演练报告的应收范围内"
            if not source:
                return None, "缺少补档来源"
            if reading is None:
                return None, "缺少可观察报告读数"

            approvals = _approvals_for(report, page, source)
            if not approvals:
                return None, f"{source} 未获批补发 {report} 第{page}页"
            approval = next(
                (item for item in approvals if _approval_covers(item, reading)),
                None,
            )
            if approval is None:
                ranges = "、".join(
                    f"{item.get('有效下限')}~{item.get('有效上限')}" for item in approvals
                )
                return None, f"读数 {reading} 不在 {source} 本轮审计有效范围（{ranges}）内"

            fingerprint = _fingerprint(payload, report=report, page=page, reading=reading)

            # 同一份内容重传：无论是否带原回条，都返回已有页面，不再计数。
            same_content = [
                row for row in _pages_for(report)
                if _text(row.get("内容指纹")) == fingerprint
            ]
            if same_content:
                same_page = [
                    row for row in same_content if _as_int(row.get("页号")) == page
                ]
                if same_page:
                    receipt = next(
                        (row for row in _receipts_for(report, page)
                         if _text(row.get("状态")) in OPEN_RECEIPT_STATUSES),
                        None,
                    )
                    return {
                        "drill": drill,
                        "page": same_page[0],
                        "receipt": receipt,
                        "adopted": next(
                            (row for row in _pages_for(report, page) if row.get("采用")), None
                        ),
                        "candidates": _pages_for(report, page),
                        "missing_pages": _missing_pages(drill),
                        "complete": not _missing_pages(drill),
                    }, f"第{page}页同一内容已收，不重复计数，缺口仍为 {','.join(map(str, _missing_pages(drill))) or '无'}"
                return None, "相同内容不能充作另外一页"

            receipt = None
            if receipt_ref:
                receipt = _find_receipt(receipt_ref)
                if receipt is None or not _belongs(receipt, report):
                    return None, f"回条 {receipt_ref} 不属于 {_drill_label(drill)}"
                if _text(receipt.get("状态")) == "已签收":
                    return None, "回条已签收，不再接收补档"
                if _as_int(receipt.get("页号")) != page:
                    return None, "补件页号与回条缺口页不一致"
            else:
                receipt = next(
                    (row for row in _receipts_for(report, page)
                     if _text(row.get("状态")) in OPEN_RECEIPT_STATUSES),
                    None,
                )

            created_receipt = False
            if receipt is None:
                receipt = {
                    "id": _next_id(store.rows(RECEIPT)),
                    "回条编号": _receipt_number(report, page),
                    "演练编号": _drill_label(drill),
                    "报告编号": report,
                    "页号": page,
                    "状态": "待补档",
                    "采用批准编号": "",
                    "采用读数": "",
                    "值班员": _text(drill.get("值班员")),
                    "开出时间": _now(),
                    "补档时间": "",
                    "签收时间": "",
                    "审计编号": "",
                    "pending": True,
                    "abnormal": True,
                }
                store.rows(RECEIPT).append(receipt)
                created_receipt = True
            if _text(receipt.get("状态")) == "已签收":
                return None, "回条已签收，不再接收补档"

            page_row = {
                "id": _next_id(store.rows(PAGE)),
                "演练编号": _drill_label(drill),
                "报告编号": report,
                "页号": page,
                "内容指纹": fingerprint,
                "读数": reading,
                "来源": source,
                "批准编号": _text(approval.get("批准编号")),
                "采用": False,
                "状态": "已收",
                "值班员": _text(drill.get("值班员")),
                "收件时间": _now(),
            }
            store.rows(PAGE).append(page_row)
            _sync_drill_gap(drill)

            if created_receipt:
                _sync_review(receipt, "待补档")

            if not _text(receipt.get("补档时间")) and not _missing_pages(drill):
                receipt["补档时间"] = _now()

            _refresh_receipt(receipt)
            status = _settle(report, drill, receipt)
            audit_row = _audit_for(receipt)
            if audit_row is not None and _text(audit_row.get("status")) != "已确认":
                # 签收前迟到的补件改变了采用批准和读数，审计详情随之刷新。
                _refresh_audit_text(receipt, audit_row,
                                    "迟到补件在签收前收妥，采用更新")
            _sync_review(receipt, status)

            if _missing_pages(drill):
                message = (
                    f"第{page}页补件已收，仍有缺页 "
                    f"{','.join(map(str, _missing_pages(drill)))}"
                )
            elif status == "待审计":
                message = f"第{page}页补件已收，缺页已补齐，回条 {receipt['回条编号']} 待审计"
            elif status == "待签收":
                message = (
                    f"第{page}页补件已在签收前收妥，回条采用 "
                    f"{receipt.get('采用批准编号')}，读数 {receipt.get('采用读数')}"
                )
            else:
                message = f"第{page}页补件已收，演练已签收"
            return {
                "drill": drill,
                "page": page_row,
                "receipt": receipt,
                "adopted": _adopt_candidate(report, page),
                "candidates": _pages_for(report, page),
                "missing_pages": _missing_pages(drill),
                "complete": not _missing_pages(drill),
            }, message

    def accept_audit(self, ref: Any, payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        payload = _payload_dict(payload, ("回条编号", "receipt"))
        remark = _text(_alias(payload, "备注", "remark", "审计意见"))
        with store.edit(DRILL, PAGE, RECEIPT, REVIEW, AUDIT):
            drill = self.find_drill(ref)
            if drill is None:
                return None, f"演练 {ref} 不存在"
            report = _report_code(drill)
            receipts = _receipts_of(
                report, _alias(payload, "回条编号", "receipt_id", "receipt")
            )
            if not receipts:
                return None, "没有可续办的补档回条"
            receipt = receipts[0]
            missing = _missing_pages(drill)
            if missing:
                return None, (
                    f"缺页未补齐（第 {','.join(map(str, missing))} 页），"
                    "不能出具已完结的审计签收"
                )
            if _text(receipt.get("状态")) == "已签收" or _text(drill.get("status")) == "已签收":
                audit_row = _audit_for(receipt)
                return {
                    "drill": drill,
                    "receipt": receipt,
                    "audit": audit_row,
                    "review": _signed_review(receipt),
                    "complete": True,
                }, "已签收，沿用原回条，未重复办结"

            _refresh_receipt(receipt)
            if not _text(receipt.get("采用批准编号")):
                return None, "缺页补件没有有效的批准来源，不能接办审计"

            existing = _audit_for(receipt)
            if existing is not None:
                # 受理回包中断后重试：沿用原回条和原审计记录。
                _refresh_audit_text(receipt, existing, remark)
                status = _settle(report, drill, receipt)
                return {
                    "drill": drill,
                    "receipt": receipt,
                    "audit": existing,
                    "review": _review_for(receipt),
                    "candidates": _pages_for(report, _as_int(receipt.get("页号")) or 0),
                    "complete": not _missing_pages(drill),
                    "status": status,
                }, "审计已接办，沿用原回条与原审计记录"

            audit_row = {
                "id": _next_id(store.rows(AUDIT)),
                "审计编号": f"AUD-{_text(receipt.get('回条编号'))}",
                "操作时间": _now(),
                "操作类型": "演练缺档审计",
                "操作详情": "",
                "负责人": _text(_alias(payload, "审计员", "负责人", "actor")) or "审计员",
                "附注": "补档结果已同步到待审清单",
                "演练编号": _drill_label(drill),
                "回条编号": _text(receipt.get("回条编号")),
                "status": "待确认",
                "pending": True,
                "abnormal": False,
            }
            store.rows(AUDIT).append(audit_row)
            receipt["审计编号"] = _text(audit_row.get("审计编号"))
            _refresh_audit_text(receipt, audit_row, remark)
            status = _settle(report, drill, receipt)
            return {
                "drill": drill,
                "receipt": receipt,
                "audit": audit_row,
                "review": _review_for(receipt),
                "candidates": _pages_for(report, _as_int(receipt.get("页号")) or 0),
                "complete": not _missing_pages(drill),
                "status": status,
            }, "审计已接办，补档结果已同步到待审清单"

    def signoff(self, ref: Any, payload: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
        payload = _payload_dict(payload, ("回条编号", "receipt"))
        with store.edit(DRILL, PAGE, RECEIPT, REVIEW, AUDIT):
            drill = self.find_drill(ref)
            if drill is None:
                return None, f"演练 {ref} 不存在"
            report = _report_code(drill)
            receipts = _receipts_of(
                report, _alias(payload, "回条编号", "receipt_id", "receipt")
            )
            if not receipts:
                return None, "没有可签收的补档回条"
            receipt = receipts[0]
            if _text(drill.get("status")) == "已签收" or _text(receipt.get("状态")) == "已签收":
                audit_row = _audit_for(receipt)
                return {
                    "drill": drill,
                    "receipt": receipt,
                    "audit": audit_row,
                    "review": _signed_review(receipt),
                    "complete": True,
                }, "已签收，未重复办结"

            missing = _missing_pages(drill)
            if missing:
                return None, (
                    f"缺页未补齐（第 {','.join(map(str, missing))} 页），不能签收"
                )
            if _text(receipt.get("审计编号")) == "":
                return None, "审计尚未接办，不能签收"
            _refresh_receipt(receipt)
            audit_row = _audit_for(receipt)
            if audit_row is None:
                return None, "关联审计记录不存在，不能签收"

            receipt["状态"] = "已签收"
            receipt["签收时间"] = _now()
            receipt["pending"] = False
            receipt["abnormal"] = False
            drill["status"] = "已签收"
            drill["pending"] = False
            drill["abnormal"] = False
            _sync_drill_gap(drill)
            audit_row["status"] = "已确认"
            audit_row["pending"] = False
            audit_row["abnormal"] = False
            review = _sync_review(receipt, "已签收")
            return {
                "drill": drill,
                "receipt": receipt,
                "audit": audit_row,
                "review": review,
                "complete": True,
            }, "演练已签收，补档结果与审计记录已归档"


class DrillPageService(BaseModuleService):
    MODULE = PAGE
    ENTITY = "演练页面"
    OPERATION_TERM = "演练页面"
    LIST_FIELDS = ["演练编号", "报告编号", "页号", "内容指纹", "读数", "来源", "批准编号", "采用", "状态", "值班员", "收件时间"]
    STATUS_ORDER = ["已收", "已作废"]


class DrillApprovalService(BaseModuleService):
    MODULE = APPROVAL
    ENTITY = "补发批准"
    OPERATION_TERM = "补发批准"
    LIST_FIELDS = ["批准编号", "演练编号", "页号", "来源", "读数", "有效下限", "有效上限", "状态", "批准时间"]
    STATUS_ORDER = ["已批准", "已作废"]


class DrillReceiptService(BaseModuleService):
    MODULE = RECEIPT
    ENTITY = "缺档回条"
    OPERATION_TERM = "缺档回条"
    LIST_FIELDS = ["回条编号", "演练编号", "报告编号", "页号", "状态", "采用批准编号", "采用读数", "值班员", "开出时间", "补档时间", "签收时间", "审计编号"]
    STATUS_ORDER = ["待补档", "待审计", "待签收", "已签收"]


class DrillReviewService(BaseModuleService):
    MODULE = REVIEW
    ENTITY = "待审清单"
    OPERATION_TERM = "待审清单"
    LIST_FIELDS = ["清单编号", "演练编号", "报告编号", "页号", "回条编号", "采用批准编号", "采用读数", "状态", "同步时间"]
    STATUS_ORDER = ["待补档", "待审计", "待签收", "已签收"]
