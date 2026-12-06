"""演练缺档续办接口：查报告缺口、回条与单页。

每一步都能单独回查：报告视图列出全部缺口与候选补件，回条视图列出
该页收到的每一份批准补件和采用的批准编号、读数，单页视图按页号或
内容指纹直接定位，方便在受理中断后凭原回条续办。
"""
from __future__ import annotations

from json import loads
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.routers.resource import require_service
from app.schemas import ActionResult

router = APIRouter(prefix="/api", tags=["演练缺档续办"])


def drill_service():
    return require_service("drill")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


async def _read_body(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw:
        return {}
    try:
        parsed = loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _result_entry(result: dict[str, Any], key: str) -> dict[str, Any]:
    entry = dict(result.get(key) or {})
    entry["result"] = result
    return entry


@router.get("/drill/{ref}/report", response_model=dict)
def get_drill_report(ref: str) -> dict[str, Any]:
    view = drill_service().report(ref)
    if view is None:
        raise HTTPException(status_code=404, detail=f"演练 {ref} 不存在")
    return view


@router.get("/drill/receipts/{receipt_ref}", response_model=dict)
def get_drill_receipt(receipt_ref: str) -> dict[str, Any]:
    view = drill_service().receipt_view(receipt_ref)
    if view is None:
        raise HTTPException(status_code=404, detail=f"缺档回条 {receipt_ref} 不存在")
    return view


@router.get("/drill/{ref}/pages/{page_ref}", response_model=dict)
def get_drill_page(ref: str, page_ref: str) -> dict[str, Any]:
    view = drill_service().report(ref)
    if view is None:
        raise HTTPException(status_code=404, detail=f"演练 {ref} 不存在")
    row = drill_service().page_view(page_ref)
    if row is None or _text(row.get("报告编号")) != view["report"]:
        raise HTTPException(status_code=404, detail=f"演练页面 {page_ref} 不存在")
    return row


@router.post("/drill/{ref}/receipts", response_model=dict)
def open_drill_receipts(ref: str) -> dict[str, Any]:
    result, message = drill_service().open_receipts(ref)
    if result is None:
        raise HTTPException(status_code=400, detail=message)
    return {**result, "ok": True, "message": message}


@router.post("/drill/{ref}/supplements", response_model=ActionResult)
async def submit_drill_supplement(ref: str, request: Request) -> ActionResult:
    payload = await _read_body(request)
    result, message = drill_service().submit_supplement(ref, payload)
    if result is None:
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=message, entry=_result_entry(result, "page"))


@router.post("/drill/{ref}/audit", response_model=ActionResult)
async def accept_drill_audit(ref: str, request: Request) -> ActionResult:
    payload = await _read_body(request)
    result, message = drill_service().accept_audit(ref, payload)
    if result is None:
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=message, entry=_result_entry(result, "receipt"))


@router.post("/drill/{ref}/signoff", response_model=ActionResult)
async def signoff_drill(ref: str, request: Request) -> ActionResult:
    payload = await _read_body(request)
    result, message = drill_service().signoff(ref, payload)
    if result is None:
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=message, entry=_result_entry(result, "receipt"))
