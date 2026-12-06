"""演练缺档续办：缺页回条、补档、审计接办、签收与回查。"""
import json

from app.services import SERVICES


def drill():
    return SERVICES["drill"]


def snapshot(*refs):
    return {
        ref: json.dumps(drill().report(ref), ensure_ascii=False, sort_keys=True)
        for ref in refs
    }


class TestDrillGapReceipt:
    def test_initial_report_has_missing_second_page(self):
        view = drill().report("B4")
        assert view["missing_pages"] == [2]
        assert view["received_pages"] == [1, 3]
        assert view["complete"] is False

    def test_open_receipt_for_missing_page_only(self):
        result, message = drill().open_receipts("B4")
        assert result is not None
        assert result["missing_pages"] == [2]
        assert [(row["回条编号"], row["页号"]) for row in result["receipts"]] == [("RCPT-B4-2", 2)]
        assert "第 2 页" in message

    def test_resubmitting_page_three_keeps_gap(self):
        drill().open_receipts("B4")
        result, message = drill().submit_supplement(
            "B4", {"页号": 3, "来源": "来源方", "读数": 5, "内容指纹": view_page3_fingerprint()},
        )
        assert result["missing_pages"] == [2]
        assert "同一内容" in message

    def test_audit_blocked_while_gap_open(self):
        drill().open_receipts("B4")
        result, message = drill().accept_audit("B4", {"回条编号": "RCPT-B4-2"})
        assert result is None
        assert "缺页未补齐" in message

    def test_same_content_cannot_fill_another_page(self):
        drill().open_receipts("B4")
        drill().submit_supplement(
            "B4", {"页号": 2, "来源": "档案员", "读数": 12, "内容": "同一份正文"},
        )
        result, message = drill().submit_supplement(
            "B4", {"页号": 3, "来源": "来源方", "读数": 5, "内容": "同一份正文"},
        )
        assert result is None
        assert "相同内容不能充作另外一页" in message
        assert drill().report("B4")["missing_pages"] == []


def view_page3_fingerprint():
    return next(row for row in drill().report("B4")["pages"] if row["页号"] == 3)["内容指纹"]


class TestDrillSupplementAdoption:
    def test_two_approved_sources_are_both_valid_but_later_is_adopted(self):
        drill().open_receipts("B4")
        first, _ = drill().submit_supplement("B4", {"页号": 2, "来源": "档案员", "读数": 12})
        assert first["receipt"]["采用批准编号"] == "APR-B4-2-档案员"
        second, _ = drill().submit_supplement("B4", {"页号": 2, "来源": "来源方", "读数": 14})
        receipt = second["receipt"]
        assert receipt["采用批准编号"] == "APR-B4-2-来源方"
        assert receipt["采用读数"] == 14
        candidates = drill().receipt_view("RCPT-B4-2")["candidates"]
        assert [(row["批准编号"], row["读数"], row["采用"]) for row in candidates] == [
            ("APR-B4-2-档案员", 12, False),
            ("APR-B4-2-来源方", 14, True),
        ]
        # 另一页仍可独立回查。
        page2 = next(row for row in candidates if row["页号"] == 2)
        assert drill().page_view(page2["内容指纹"])["读数"] == 12

    def test_reader_outside_approved_range_rejected(self):
        drill().open_receipts("B4")
        result, message = drill().submit_supplement(
            "B4", {"页号": 2, "来源": "来源方", "读数": 11},
        )
        assert result is None
        assert "有效范围" in message

    def test_unapproved_source_rejected(self):
        drill().open_receipts("B4")
        result, message = drill().submit_supplement(
            "B4", {"页号": 2, "来源": "第三方", "读数": 12},
        )
        assert result is None
        assert "未获批" in message

    def test_audit_records_adopted_approval_and_reading(self):
        drill().open_receipts("B4")
        drill().submit_supplement("B4", {"页号": 2, "来源": "档案员", "读数": 12})
        drill().submit_supplement("B4", {"页号": 2, "来源": "来源方", "读数": 14})
        result, message = drill().accept_audit("B4", {"回条编号": "RCPT-B4-2"})
        assert result is not None
        audit = result["audit"]
        assert "APR-B4-2-来源方" in audit["操作详情"]
        assert "14" in audit["操作详情"]
        assert "未指定采用来源" in audit["操作详情"]
        review = drill().report("B4")["reviews"][0]
        assert review["采用批准编号"] == "APR-B4-2-来源方"
        assert review["采用读数"] == 14


class TestDrillIdempotenceAndIsolation:
    def test_audit_retry_keeps_one_row_and_receipt(self):
        drill().open_receipts("B4")
        drill().submit_supplement("B4", {"页号": 2, "来源": "档案员", "读数": 12})
        first, _ = drill().accept_audit("B4", {"回条编号": "RCPT-B4-2"})
        second, message = drill().accept_audit("B4", {"回条编号": "RCPT-B4-2"})
        assert second["audit"]["审计编号"] == first["audit"]["审计编号"]
        assert "沿用" in message
        assert len(drill().report("B4")["audits"]) == 1

    def test_signoff_retry_creates_no_second_close(self):
        drill().open_receipts("B4")
        drill().submit_supplement("B4", {"页号": 2, "来源": "来源方", "读数": 14})
        drill().accept_audit("B4", {"回条编号": "RCPT-B4-2"})
        first, _ = drill().signoff("B4", {"回条编号": "RCPT-B4-2"})
        second, message = drill().signoff("B4", {"回条编号": "RCPT-B4-2"})
        assert second["drill"]["status"] == "已签收"
        assert second["receipt"]["签收时间"] == first["receipt"]["签收时间"]
        assert "未重复办结" in message
        assert drill().report("B4")["drill"]["status"] == "已签收"

    def test_reopening_signed_drill_is_refused(self):
        before = snapshot("B3")
        result, message = drill().open_receipts("B3")
        assert result is None
        assert "不因补档重开" in message
        result, message = drill().submit_supplement("B3", {"页号": 2, "来源": "来源方", "读数": 11})
        assert result is None
        drill().accept_audit("B3", {"回条编号": "RCPT-B3"})
        drill().signoff("B3", {"回条编号": "RCPT-B3"})
        assert snapshot("B3") == before

    def test_three_pages_present_receipt_targets_second_page(self):
        view = drill().report("B4")
        assert sorted(view["received_pages"]) == [1, 3]
        result, _ = drill().open_receipts("B4")
        assert [row["页号"] for row in result["receipts"]] == [2]
