"""参数统计领域服务"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import comparison_evidence as evidence_service
from app.store import store


class ParameterStatService(BaseModuleService):
    MODULE = "parameter_stat"
    ENTITY = "统计成果"
    LIST_FIELDS = ["统计范围", "参数名称", "样本数量", "最大值", "最小值", "标准差", "统计人", "备注说明"]
    REQUIRED_FIELDS = ["统计范围", "参数名称", "样本数量"]
    STATUS_ORDER = ["待统计", "已统计", "已复核", "需修正"]
    ACTION_RULES = {"提交统计": "已统计", "复核通过": "已复核", "申请修正": "需修正"}
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action != "复核通过":
            return super().run_action(entry_id, action, context)
        return self.review(entry_id, context or {})

    def review(
        self,
        entry_id: int,
        context: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        """参数统计复核：关联对照取证单，按真正采用的测次重新核定样本数量。

        规则：
        - 复核请求必须关联一张有效的对照取证单，且取证单指向本统计成果；
        - 已发布（已复核）统计只能按原冻结的参考深度和原始测次核对，
          不允许用新一轮测次替换历史依据；
        - 采用测次必须落在参考深度容许误差内、同工程同钻孔同试验类型，
          带异常标记的只作解释，跳级的拒绝；
        - 同一测次在本轮样本量中只能计一次；
        - 复核成功返回统计回执，回执列出实际入样测次，可逐笔查询原位测试。
        """
        stat = store.find(self.MODULE, entry_id)
        if stat is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if stat.get("status") == "需修正":
            return None, "统计成果处于需修正状态，请修正后重新提交统计再复核"

        evidence_id = self._evidence_id(context)
        evidence = evidence_service.get_evidence(evidence_id) if evidence_id is not None else None
        if evidence is None:
            return None, "参数统计复核必须关联对照取证单（evidence_id）"
        if evidence.get("statistic_id") is not None and evidence["statistic_id"] != entry_id:
            return None, (
                f"对照取证单 {evidence.get('evidence_no')} 关联的是统计成果 "
                f"{evidence['statistic_id']}，不是 {entry_id}"
            )
        published = stat.get("status") == "已复核"

        frozen_depth = evidence_service.stored_reference_depth(stat)
        frozen_ids = evidence_service.stored_adopted_ids(stat)
        adopted_ids, parse_errors = evidence_service.resolve_occurrence_refs(
            context.get("adopted_occurrence_ids")
        )
        depth = evidence_service.parse_float(context.get("reference_depth"))
        if parse_errors:
            return None, "；".join(parse_errors)

        if published:
            # 已发布统计：以历史冻结的参考深度和原始测次为准，不接受替换。
            if not frozen_ids:
                return None, "已发布统计缺少原始采用测次记录，无法按历史依据核对"
            if adopted_ids and sorted(set(adopted_ids)) != sorted(frozen_ids):
                return None, "已发布统计不接受新一轮测次替换历史依据，请按原始采用测次核对"
            if depth is not None and frozen_depth is not None and abs(depth - frozen_depth) > 1e-9:
                return None, (
                    f"已发布统计的参考深度为 {frozen_depth:g}m，"
                    f"与复核请求的 {depth:g}m 不一致，不能替换历史依据"
                )
            adopted_ids = list(frozen_ids)
            depth = frozen_depth
        else:
            if not adopted_ids:
                adopted_ids = list(evidence.get("selected_occurrence_ids") or [])
            if depth is None:
                depth = evidence_service.parse_float(evidence.get("reference_depth"))
            if depth is None:
                return None, "复核请求缺少参考深度，无法核对采用测次"

        if not adopted_ids:
            return None, "复核请求没有给出实际采用的测次"

        tolerance = evidence_service.parse_float(context.get("tolerance"))
        if tolerance is None:
            tolerance = evidence_service.parse_float(evidence.get("tolerance"))
        if tolerance is None:
            tolerance = evidence_service.DEFAULT_TOLERANCE

        project = evidence_service.project_for_borehole(str(evidence.get("borehole", "")))
        borehole = str(evidence.get("borehole", "")).strip()
        test_type = str(evidence.get("test_type", "")).strip()

        views: list[dict[str, Any]] = []
        for occurrence_id in adopted_ids:
            row = store.find("in_situ_test", occurrence_id)
            if row is None:
                return None, f"采用测次 id={occurrence_id} 不存在或已归档"
            views.append(evidence_service.classify_occurrence(
                row,
                reference_depth=depth,
                tolerance=tolerance,
                project=project,
                borehole=borehole,
                test_type=test_type,
            ))

        if len(set(adopted_ids)) != len(adopted_ids):
            return None, "同一测次在本轮样本量中只能计一次，采用测次不能重复"
        for view in views:
            if not (view["same_project"] and view["same_borehole"] and view["same_test_type"]):
                return None, f"测次 {view.get('测试编号')} 不属于对照取证单的同工程同钻孔同试验类型组合"
            if view["abnormal_marked"]:
                return None, f"测次 {view.get('测试编号')} 带异常标记，只能解释争议，不能计入样本量"
            if not view["count_allowed"]:
                return None, f"测次 {view.get('测试编号')} {view['disposition']}，不能计入样本量"

        previous_sample_count = stat.get("样本数量")
        stat["样本数量"] = len(views)
        stat["status"] = "已复核"
        stat["pending"] = False
        stat["abnormal"] = False
        stat["_adopted_occurrence_ids"] = list(adopted_ids)
        stat["_reference_depth"] = depth
        stat["_evidence_id"] = evidence_id
        if evidence.get("statistic_id") is None:
            evidence["statistic_id"] = entry_id

        receipt = {
            "id": max(
                (int(item.get("id", 0)) for item in store.documents("stat_receipt")),
                default=0,
            ) + 1,
            "receipt_no": "",
            "statistic_id": entry_id,
            "statistic_range": stat.get("统计范围"),
            "parameter_name": stat.get("参数名称"),
            "evidence_id": evidence_id,
            "evidence_no": evidence.get("evidence_no"),
            "borehole": borehole,
            "test_type": test_type,
            "reference_depth": depth,
            "tolerance": tolerance,
            "adopted_occurrence_ids": list(adopted_ids),
            "adopted_occurrences": [
                self._occurrence_receipt(view) for view in views
            ],
            "history_checked": published,
            "sample_count_previous": previous_sample_count,
            "sample_count": len(views),
            "query_hint": "回执中的每笔测次可按 query_url 查询 /api/in_situ_test/{id}",
        }
        receipt["receipt_no"] = f"HZ-{receipt['id']:04d}"
        store.documents("stat_receipt").append(receipt)
        stat["_receipt_id"] = receipt["id"]

        return stat, (
            f"统计成果 {entry_id} 复核通过，样本数量按实际采用测次核定为 {len(views)} 笔，"
            f"统计回执 {receipt['receipt_no']}"
        )

    @staticmethod
    def _evidence_id(context: dict[str, Any]) -> int | None:
        raw = context.get("evidence_id")
        if raw is not None and str(raw).strip():
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None
        evidence_no = str(context.get("evidence_no") or "").strip()
        if evidence_no:
            for item in store.documents("comparison_evidence"):
                if str(item.get("evidence_no")) == evidence_no:
                    return int(item.get("id", 0))
        return None

    @staticmethod
    def _occurrence_receipt(view: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(view.get("id", 0)),
            "测试编号": view.get("测试编号"),
            "测试钻孔": view.get("测试钻孔"),
            "测试类型": view.get("测试类型"),
            "测试深度(m)": view.get("测试深度(m)"),
            "测试结果": view.get("测试结果"),
            "occurrence_depth": view.get("occurrence_depth"),
            "depth_delta": view.get("depth_delta"),
            "disposition": view.get("disposition"),
            "reason": view.get("reason"),
            "query_url": view.get("query_url"),
        }