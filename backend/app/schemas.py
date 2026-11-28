"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    # 复核取证单/回执不是业务模块行，单独挂在 document 上返回。
    document: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 复核请求可附带对照取证单和实际采用的测次；其他动作忽略这些字段。
    evidence_id: int | None = None
    evidence_no: str | None = None
    adopted_occurrence_ids: list[int] | str | None = None
    reference_depth: float | None = None
    decision: str | None = None
    tolerance: float | None = None
