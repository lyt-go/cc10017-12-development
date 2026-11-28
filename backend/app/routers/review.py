"""复核取证路由：对照取证单、统计回执、按测试类型和深度查找可比测次。

这些路径必须注册在通用资源路由 `/api/{module}` 之前，
否则 `/api/in_situ_test/{entry_id}` 的 int 解析会把固定路径当成 id。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import ActionResult, EntryPayload
from app.services import comparison_evidence as evidence_service
from app.services import service_for
from app.store import store

router = APIRouter(prefix="/api", tags=["复核取证"])


def _evidence_payload(evidence: dict[str, Any]) -> dict[str, Any]:
    return evidence


@router.get("/in_situ_test/comparables")
def find_comparables(
    borehole: str = Query(description="测试钻孔，例如 ZK-A1"),
    test_type: str = Query(description="测试类型，例如 标准贯入试验"),
    depth: float = Query(description="参考深度(m)"),
    tolerance: float | None = Query(default=None, description="容许误差(m)，默认 0.05"),
    project: str | None = Query(default=None, description="工程编号，默认按钻孔所属项目"),
) -> dict[str, Any]:
    """按测试类型和深度查找同孔可比测次：区分可比、仅解释和拒绝跳级。"""
    tolerance_value = evidence_service.DEFAULT_TOLERANCE if tolerance is None else tolerance
    if tolerance_value < 0:
        raise HTTPException(status_code=400, detail="容许误差不能为负")
    payload = evidence_service.comparables_payload(
        borehole=borehole.strip(),
        test_type=test_type.strip(),
        reference_depth=depth,
        tolerance=tolerance_value,
        project=(project or "").strip() or None,
    )
    return payload


@router.post("/parameter_stat/comparison_evidence", response_model=ActionResult)
def create_comparison_evidence(payload: EntryPayload) -> ActionResult:
    """生成对照取证单：校验组合是否同工程同钻孔同试验类型，并列出补报新测次。"""
    valid, message, evidence = evidence_service.create_evidence(payload.values)
    return ActionResult(ok=valid, message=message, entry=evidence, document=evidence)


@router.get("/parameter_stat/comparison_evidence")
def list_comparison_evidence(
    statistic_id: int | None = Query(default=None, description="按统计成果 id 过滤"),
) -> dict[str, Any]:
    items, total = evidence_service.list_evidence(statistic_id)
    return {"items": items, "total": total}


@router.get("/parameter_stat/comparison_evidence/{evidence_id}")
def get_comparison_evidence(evidence_id: int) -> dict[str, Any]:
    evidence = evidence_service.get_evidence(evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail=f"对照取证单 {evidence_id} 不存在")
    return _evidence_payload(evidence)


@router.get("/parameter_stat/receipt")
def list_receipts(
    statistic_id: int | None = Query(default=None, description="按统计成果 id 过滤"),
) -> dict[str, Any]:
    items = list(store.documents("stat_receipt"))
    if statistic_id is not None:
        items = [item for item in items if int(item.get("statistic_id", 0)) == statistic_id]
    return {"items": items, "total": len(items)}


@router.get("/parameter_stat/receipt/{receipt_id}")
def get_receipt(receipt_id: int) -> dict[str, Any]:
    receipt = evidence_service.get_receipt(receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"统计回执 {receipt_id} 不存在")
    return receipt


@router.get("/parameter_stat/{stat_id}/receipt")
def get_stat_receipt(stat_id: int) -> dict[str, Any]:
    receipt = evidence_service.receipt_for_stat(stat_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"统计成果 {stat_id} 尚无复核回执")
    return receipt


@router.get("/in_situ_test/{entry_id}")
def get_occurrence(entry_id: int) -> dict[str, Any]:
    """逐笔查询原位测试记录，供统计员从回执核对实际入样测次。"""
    service = service_for("in_situ_test")
    if service is None:
        raise HTTPException(status_code=404, detail="未知业务模块：in_situ_test")
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"测试记录 {entry_id} 不存在或已归档")
    return entry
