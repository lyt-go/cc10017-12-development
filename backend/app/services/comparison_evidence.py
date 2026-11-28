"""对照取证单：按测试类型和深度查找同孔可比测次，供参数统计复核取证。

业务规则（与参数统计复核接口共用）：
- 一个组合里的两条记录必须属于同一工程、同一钻孔、同一试验类型；
- 只能在参考深度 ± 容许误差内选取可比测次；
- 深度跳出容许误差范围的测次按「跳级」拒绝，不能作为已确认的计数记录；
- 带异常标记的测次只能作为争议解释，不进入样本量；
- 取证单会把「测试员已选的两条」与「补报后命中容许误差的新测次」分开列出，
  复核时可据此选择沿用原组合，或退回核对新测次。
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

from app.store import store

DEFAULT_TOLERANCE = 0.05

DISPOSITION_COMPARABLE = "可比测次"
DISPOSITION_EXPLAIN = "仅作解释（异常标记）"
DISPOSITION_REJECT_JUMP = "拒绝：跳级"
DISPOSITION_REJECT_RANGE = "拒绝：超出容许误差"
DISPOSITION_MISMATCH = "不匹配组合"

COUNTABLE = "可比"
EXPLANATION = "解释"
REJECTED = "拒绝"


def parse_depth(value: Any) -> float | None:
    """把「11.98」「11.97-11.99」这类深度值换算成用于比较的代表深度。

    单值直接返回；区间取中点。这样同一次测试无论录成单点还是回次区间，
    都能与参考深度做同一套容许误差判断。
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    # 先按区间分隔符切段再取数，避免把「35.0-35.45」里的减号当成负号。
    parts = [part for part in re.split(r"~|—|–|\s+-\s+|(?<=\d)-(?=\d)", text) if part.strip()]
    numbers = re.findall(r"[-+]?\d+(?:\.\d+)?", " ".join(parts))
    if not numbers:
        return None
    try:
        if len(parts) >= 2 and len(numbers) >= 2:
            return round((float(numbers[0]) + float(numbers[1])) / 2, 6)
        return round(float(numbers[0]), 6)
    except ValueError:
        return None


def parse_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"[-+]?\d+(?:\.\d+)?", str(value))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "y", "是", "有"}


def project_for_borehole(borehole: str, boreholes: list[dict[str, Any]] | None = None) -> str | None:
    for row in boreholes or store.rows("borehole_record"):
        if str(row.get("钻孔编号", "")).strip() == str(borehole).strip():
            return str(row.get("所属项目", "")).strip() or None
    return None


def resolve_occurrence_refs(value: Any) -> tuple[list[int], list[str]]:
    """把测次 id、测试编号或逗号分隔文本统一解析成测次 id。"""
    if value is None:
        return [], []
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        raw_items: list[Any] = [value]
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        text = str(value).strip()
        if not text:
            return [], []
        if text.startswith("["):
            try:
                loaded = json.loads(text)
                raw_items = loaded if isinstance(loaded, list) else [loaded]
            except json.JSONDecodeError:
                return [], [f"无法解析测次列表：{text}"]
        else:
            raw_items = [item for item in re.split(r"[,，、;；\s]+", text) if item]

    ids: list[int] = []
    errors: list[str] = []
    for item in raw_items:
        text = str(item).strip()
        if not text:
            continue
        if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
            ids.append(int(text))
            continue
        match = [
            int(row.get("id", 0)) for row in store.rows("in_situ_test")
            if str(row.get("测试编号", "")).strip() == text
        ]
        if match:
            ids.append(match[0])
        else:
            errors.append(f"测次「{text}」不存在")
    return ids, errors


def stored_adopted_ids(stat: dict[str, Any]) -> list[int]:
    """读取统计成果已冻结的原始入样测次。"""
    raw = stat.get("_adopted_occurrence_ids")
    if isinstance(raw, list):
        return [int(item) for item in raw]
    if raw:
        ids, _ = resolve_occurrence_refs(raw)
        if ids:
            return ids
    for key in ("采用测次", "入样测次"):
        if stat.get(key):
            ids, _ = resolve_occurrence_refs(stat.get(key))
            if ids:
                return ids
    return []


def stored_reference_depth(stat: dict[str, Any]) -> float | None:
    for key in ("_reference_depth", "参考深度(m)", "参考深度"):
        depth = parse_float(stat.get(key))
        if depth is not None:
            return depth
    return None


def _occurrence_project(row: dict[str, Any], boreholes: list[dict[str, Any]] | None = None) -> str | None:
    explicit = str(row.get("所属项目", "")).strip()
    if explicit:
        return explicit
    return project_for_borehole(str(row.get("测试钻孔", "")), boreholes)


def occurrence_is_abnormal(row: dict[str, Any]) -> bool:
    return (
        bool(row.get("abnormal"))
        or parse_bool(row.get("异常标记"))
        or str(row.get("status", "")).strip() == "异常数据"
    )


def occurrence_is_explicit_jump(row: dict[str, Any]) -> bool:
    marker = str(row.get("计数状态", row.get("跳级", ""))).strip()
    return (
        parse_bool(row.get("跳级"))
        or bool(row.get("跳级标记"))
        or marker in {"跳级", DISPOSITION_REJECT_JUMP}
    )


def classify_occurrence(
    row: dict[str, Any],
    *,
    reference_depth: float,
    tolerance: float,
    project: str | None,
    borehole: str,
    test_type: str,
    boreholes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """给单笔原位测试定性：可比 / 仅解释 / 拒绝跳级 / 组合不匹配。"""
    depth = parse_depth(row.get("测试深度(m)", row.get("测试深度")))
    delta = round(depth - reference_depth, 6) if depth is not None else None
    row_project = _occurrence_project(row, boreholes)
    same_project = project is None or row_project == project
    same_borehole = str(row.get("测试钻孔", "")).strip() == str(borehole).strip()
    same_type = str(row.get("测试类型", "")).strip() == str(test_type).strip()
    within_tolerance = delta is not None and abs(delta) <= tolerance + 1e-9
    abnormal = occurrence_is_abnormal(row)
    explicit_jump = occurrence_is_explicit_jump(row)

    reasons: list[str] = []
    if not same_project:
        reasons.append(f"测次属于工程 {row_project or '未知'}，与组合工程 {project} 不一致")
    if not same_borehole:
        reasons.append(f"测次属于钻孔 {row.get('测试钻孔') or '未知'}，与组合钻孔 {borehole} 不一致")
    if not same_type:
        reasons.append(f"测次类型 {row.get('测试类型') or '未知'} 与组合类型 {test_type} 不一致")

    if not (same_project and same_borehole and same_type):
        disposition = DISPOSITION_MISMATCH
        bucket = REJECTED
        count_allowed = False
    elif abnormal:
        disposition = DISPOSITION_EXPLAIN
        bucket = EXPLANATION
        count_allowed = False
        reasons.append("带异常标记，只能用于解释争议，不计入样本量")
    elif explicit_jump:
        disposition = DISPOSITION_REJECT_JUMP
        bucket = REJECTED
        count_allowed = False
        reasons.append("测次带有跳级标记，作为已确认的计数记录须拒绝")
    elif not within_tolerance:
        disposition = DISPOSITION_REJECT_RANGE
        bucket = REJECTED
        count_allowed = False
        if depth is None:
            reasons.append("测试深度无法解析，不能确认在同一深度等级")
        else:
            reasons.append(
                f"深度 {depth:g}m 相对参考深度 {reference_depth:g}m 偏差 {delta:g}m，"
                f"超出容许误差 ±{tolerance:g}m，不能计入可比样本"
            )
    else:
        disposition = DISPOSITION_COMPARABLE
        bucket = COUNTABLE
        count_allowed = True
        reasons.append(
            f"深度 {depth:g}m 与参考深度 {reference_depth:g}m 相差 {delta:g}m，在容许误差 ±{tolerance:g}m 内"
        )

    view = dict(row)
    view.update({
        "occurrence_depth": depth,
        "depth_delta": delta,
        "within_tolerance": within_tolerance,
        "same_project": same_project,
        "same_borehole": same_borehole,
        "same_test_type": same_type,
        "project": row_project,
        "abnormal_marked": abnormal,
        "jump_level": explicit_jump,
        "disposition": disposition,
        "计数状态": disposition,
        "count_allowed": count_allowed,
        "可计数": count_allowed,
        "bucket": bucket,
        "reason": "；".join(reasons),
        "query_url": f"/api/in_situ_test/{int(row.get('id', 0))}",
    })
    return view


def comparable_occurrences(
    *,
    borehole: str,
    test_type: str,
    reference_depth: float,
    tolerance: float = DEFAULT_TOLERANCE,
    project: str | None = None,
) -> list[dict[str, Any]]:
    """按测试类型、钻孔和参考深度列出可比测次（含异常解释和跳级拒绝项）。"""
    boreholes = store.rows("borehole_record")
    rows = []
    for row in store.rows("in_situ_test"):
        if str(row.get("测试钻孔", "")).strip() != str(borehole).strip():
            continue
        if str(row.get("测试类型", "")).strip() != str(test_type).strip():
            continue
        row_project = _occurrence_project(row, boreholes)
        if project is not None and row_project != project:
            continue
        rows.append(row)

    views = [
        classify_occurrence(
            row,
            reference_depth=reference_depth,
            tolerance=tolerance,
            project=project,
            borehole=borehole,
            test_type=test_type,
            boreholes=boreholes,
        )
        for row in rows
    ]
    views.sort(key=lambda item: (
        item["occurrence_depth"] is None,
        item["occurrence_depth"] if item["occurrence_depth"] is not None else 0,
        int(item.get("id", 0)),
    ))
    return views


def comparables_payload(
    *,
    borehole: str,
    test_type: str,
    reference_depth: float,
    tolerance: float = DEFAULT_TOLERANCE,
    project: str | None = None,
) -> dict[str, Any]:
    if project is None:
        project = project_for_borehole(borehole)
    views = comparable_occurrences(
        borehole=borehole, test_type=test_type,
        reference_depth=reference_depth, tolerance=tolerance, project=project,
    )
    return {
        "borehole": borehole,
        "test_type": test_type,
        "project": project,
        "reference_depth": reference_depth,
        "tolerance": tolerance,
        "total": len(views),
        "counts": {
            "comparable": sum(1 for v in views if v["bucket"] == COUNTABLE),
            "explanation": sum(1 for v in views if v["bucket"] == EXPLANATION),
            "rejected": sum(1 for v in views if v["bucket"] == REJECTED),
        },
        "items": views,
    }


def _payload_map(payload: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    nested = payload.get("values")
    return nested if isinstance(nested, dict) else payload


def _pick(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return None


def statistic_snapshot(stat_id: int | None) -> dict[str, Any] | None:
    if stat_id is None:
        return None
    stat = store.find("parameter_stat", int(stat_id))
    if stat is None:
        return None
    ids = stored_adopted_ids(stat)
    return {
        "statistic_id": int(stat.get("id", 0)),
        "status": stat.get("status"),
        "published": str(stat.get("status", "")) == "已复核",
        "统计范围": stat.get("统计范围"),
        "参数名称": stat.get("参数名称"),
        "样本数量": stat.get("样本数量"),
        "reference_depth": stored_reference_depth(stat),
        "adopted_occurrence_ids": ids,
        "adopted_occurrences": [
            _full_occurrence_view(store.find("in_situ_test", occurrence_id), None)
            for occurrence_id in ids
            if store.find("in_situ_test", occurrence_id) is not None
        ],
    }


def _full_occurrence_view(row: dict[str, Any], reference: dict[str, Any] | None) -> dict[str, Any]:
    view = dict(row)
    view["query_url"] = f"/api/in_situ_test/{int(row.get('id', 0))}"
    if reference is not None:
        view.update({
            "occurrence_depth": reference.get("occurrence_depth"),
            "depth_delta": reference.get("depth_delta"),
            "disposition": reference.get("disposition"),
            "count_allowed": reference.get("count_allowed"),
            "reason": reference.get("reason"),
        })
    return view


def create_evidence(payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    data = _payload_map(payload)
    borehole = str(_pick(data, "borehole", "测试钻孔", "钻孔", "钻孔编号") or "").strip()
    test_type = str(_pick(data, "test_type", "测试类型", "试验类型") or "").strip()
    reference_depth = parse_float(_pick(data, "reference_depth", "参考深度(m)", "参考深度", "depth", "测试深度(m)"))
    tolerance = parse_float(_pick(data, "tolerance", "容许误差(m)", "容许误差", "允许误差"))
    if tolerance is None:
        tolerance = DEFAULT_TOLERANCE
    project = str(_pick(data, "project", "所属项目", "项目编号") or "").strip() or None
    selected_raw = _pick(
        data, "selected_occurrence_ids", "occurrence_ids", "采用测次", "选用测次",
        "selected", "测次", "入样测次",
    )
    stat_id_raw = _pick(data, "statistic_id", "parameter_stat_id", "统计成果id", "统计成果编号")
    stat_id = int(stat_id_raw) if str(stat_id_raw or "").isdigit() else None

    errors: list[str] = []
    if not borehole:
        errors.append("缺少测试钻孔")
    if not test_type:
        errors.append("缺少测试类型")
    if reference_depth is None:
        errors.append("缺少参考深度")
    if tolerance < 0:
        errors.append("容许误差不能为负")

    resolved_ids, resolve_errors = resolve_occurrence_refs(selected_raw)
    errors.extend(resolve_errors)
    if not resolved_ids:
        errors.append("至少需要选择两条原位测次构成对照组合")
    if len(resolved_ids) != 2:
        errors.append(f"对照组合必须由两条记录构成，当前为 {len(resolved_ids)} 条")
    if len(set(resolved_ids)) != len(resolved_ids):
        errors.append("对照组合中的测次不能重复，每条测次只能计一次")

    derived_project = project_for_borehole(borehole) if borehole else None
    if project and derived_project and project != derived_project:
        errors.append(f"钻孔 {borehole} 属于工程 {derived_project}，与指定工程 {project} 不一致")
    if derived_project:
        project = derived_project

    selected_views: list[dict[str, Any]] = []
    selected_rows: list[dict[str, Any]] = []
    for occurrence_id in resolved_ids:
        row = store.find("in_situ_test", occurrence_id)
        if row is None:
            errors.append(f"测次 id={occurrence_id} 不存在或已归档")
            continue
        selected_rows.append(row)
        selected_views.append(
            classify_occurrence(
                row,
                reference_depth=reference_depth or 0.0,
                tolerance=tolerance,
                project=project,
                borehole=borehole,
                test_type=test_type,
            )
        )

    same_project = len({view["project"] for view in selected_views}) == 1 if selected_views else False
    same_borehole = all(view["same_borehole"] for view in selected_views) if selected_views else False
    same_type = all(view["same_test_type"] for view in selected_views) if selected_views else False
    if selected_views and not (same_project and same_borehole and same_type):
        errors.append("组合中的两条记录必须属于同工程同一钻孔及同试验类型")
    for view in selected_views:
        if not view["same_project"] or not view["same_borehole"] or not view["same_test_type"]:
            continue
        if view["abnormal_marked"]:
            errors.append(f"测次 {view.get('测试编号')} 带异常标记，只能解释争议，不能计入样本")
        elif not view["count_allowed"]:
            errors.append(
                f"测次 {view.get('测试编号')} {view['disposition']}，不能作为已确认的计数记录"
            )

    all_views = comparable_occurrences(
        borehole=borehole or "", test_type=test_type or "",
        reference_depth=reference_depth or 0.0, tolerance=tolerance, project=project,
    ) if borehole and test_type and reference_depth is not None else []
    selected_ids = set(resolved_ids)
    new_matches = [
        view for view in all_views
        if view["bucket"] == COUNTABLE and int(view.get("id", 0)) not in selected_ids
    ]
    abnormal_explanations = [
        view for view in all_views
        if view["bucket"] == EXPLANATION and int(view.get("id", 0)) not in selected_ids
    ]
    rejected_occurrences = [
        view for view in all_views
        if view["bucket"] == REJECTED and int(view.get("id", 0)) not in selected_ids
    ]

    valid = not errors
    pair_valid = valid and len(selected_views) == 2
    # 补报测次也命中容许误差时，原组合不能直接定稿：样本范围可能变化，
    # 必须退回核对新测次后再决定采用哪些测次。
    can_reuse_pair = pair_valid and not new_matches
    if not pair_valid:
        verdict = "组合不成立，不能送复核"
    elif new_matches:
        verdict = "不能直接沿用原组合，需退回核对新测次"
    else:
        verdict = "可沿用原组合"
    decision_options = ["沿用原组合", "退回核对新测次"] if pair_valid else []
    recommendation = (
        "存在补报测次命中容许误差，需由统计员确认本次能否沿用这对，或退回核对新测次"
        if pair_valid and new_matches
        else "原组合可用于本次复核" if pair_valid else "组合不成立，不能送复核"
    )

    evidence_id = max(
        (int(item.get("id", 0)) for item in store.documents("comparison_evidence")),
        default=0,
    ) + 1
    evidence: dict[str, Any] = {
        "id": evidence_id,
        "evidence_no": f"QZ-{evidence_id:04d}",
        "borehole": borehole,
        "test_type": test_type,
        "project": project,
        "reference_depth": reference_depth,
        "tolerance": tolerance,
        "selected_occurrence_ids": resolved_ids,
        "combination": {
            "occurrence_count": len(resolved_ids),
            "same_project": same_project,
            "same_borehole": same_borehole,
            "same_test_type": same_type,
            "valid": valid,
        },
        "selected_occurrences": selected_views,
        "comparables": all_views,
        "new_matches": new_matches,
        "abnormal_explanations": abnormal_explanations,
        "rejected_occurrences": rejected_occurrences,
        "pair_reusable": can_reuse_pair,
        "can_reuse_pair": can_reuse_pair,
        "verdict": verdict,
        "decision_required": pair_valid and bool(new_matches),
        "decision_options": decision_options,
        "recommendation": recommendation,
        "valid": valid,
        "errors": errors,
        "statistic_id": stat_id,
        "historical_statistic": statistic_snapshot(stat_id),
    }
    store.documents("comparison_evidence").append(evidence)

    if not valid:
        message = f"对照取证单 {evidence['evidence_no']} 组合不成立：{'；'.join(errors)}"
    elif can_reuse_pair:
        message = (
            f"对照取证单 {evidence['evidence_no']} 已生成：组合成立，可沿用原组合送参数统计复核"
        )
    else:
        message = (
            f"对照取证单 {evidence['evidence_no']} 已生成：组合成立，"
            f"但补报测次命中容许误差，需退回核对新测次后再送复核"
        )
    return valid, message, evidence


def get_evidence(evidence_id: int) -> dict[str, Any] | None:
    for item in store.documents("comparison_evidence"):
        if int(item.get("id", 0)) == int(evidence_id):
            return item
    return None


def list_evidence(statistic_id: int | None = None) -> tuple[list[dict[str, Any]], int]:
    items = list(store.documents("comparison_evidence"))
    if statistic_id is not None:
        items = [item for item in items if item.get("statistic_id") == statistic_id]
    return items, len(items)


def receipt_for_stat(stat_id: int) -> dict[str, Any] | None:
    for receipt in reversed(store.documents("stat_receipt")):
        if int(receipt.get("statistic_id", 0)) == int(stat_id):
            return receipt
    return None


def get_receipt(receipt_id: int) -> dict[str, Any] | None:
    for receipt in store.documents("stat_receipt"):
        if int(receipt.get("id", 0)) == int(receipt_id):
            return receipt
    return None


def unique_ids(ids: Iterable[int]) -> list[int]:
    seen: set[int] = set()
    ordered: list[int] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            ordered.append(item)
    return ordered
