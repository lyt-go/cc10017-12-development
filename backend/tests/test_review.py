"""参数统计复核取证测试：同孔原位测试互校、对照取证单与统计回执。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)


def _make_stat(**values) -> int:
    response = client.post("/api/parameter_stat", json={"values": values})
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True, data["message"]
    return int(data["entry"]["id"])


def _make_evidence(**values) -> dict:
    response = client.post(
        "/api/parameter_stat/comparison_evidence", json={"values": values})
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True, data["message"]
    return data["document"]


class TestComparablesLookup:
    """按测试类型和深度查找同孔可比测次"""

    def test_lookup_classifies_equals_explains_and_rejects(self):
        response = client.get("/api/in_situ_test/comparables", params={
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "depth": 12.0,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["project"] == "PROJ-0001"
        assert data["tolerance"] == 0.05
        by_code = {item["测试编号"]: item for item in data["items"]}

        # 11.98 / 12.02 / 12.00 都命中容许误差，可作可比测次
        for code in ("WS-A1-03", "WS-A1-04", "WS-A1-05"):
            assert by_code[code]["disposition"] == "可比测次"
            assert by_code[code]["count_allowed"] is True
            assert abs(by_code[code]["depth_delta"]) <= 0.05

        # 有异常标记的测次只用于解释争议，不计数
        assert by_code["WS-A1-06"]["abnormal_marked"] is True
        assert by_code["WS-A1-06"]["disposition"].startswith("仅作解释")
        assert by_code["WS-A1-06"]["count_allowed"] is False

        # 跳级测次明确拒绝；超出容许误差的测次也不计入
        assert by_code["WS-A1-07"]["disposition"] == "拒绝：跳级"
        assert by_code["WS-A1-07"]["count_allowed"] is False
        assert by_code["WS-A1-01"]["bucket"] == "拒绝"

        assert data["counts"] == {"comparable": 3, "explanation": 1, "rejected": 2}

    def test_other_test_type_not_mixed_in(self):
        response = client.get("/api/in_situ_test/comparables", params={
            "borehole": "ZK-A1", "test_type": "静力触探试验", "depth": 12.0,
        })
        data = response.json()
        assert [item["id"] for item in data["items"]] == [2]

    def test_negative_tolerance_rejected(self):
        response = client.get("/api/in_situ_test/comparables", params={
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "depth": 12.0,
            "tolerance": -0.1,
        })
        assert response.status_code == 400


class TestComparisonEvidence:
    """对照取证单：组合约束与补报测次识别"""

    def test_evidence_marks_pair_reusable_and_new_match(self):
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            project="PROJ-0001", selected_occurrence_ids=[4, 5], statistic_id=4,
        )
        assert evidence["valid"] is True
        assert evidence["combination"] == {
            "occurrence_count": 2, "same_project": True, "same_borehole": True,
            "same_test_type": True, "valid": True,
        }
        # 补报测次也命中容许误差：原组合不能直接沿用，须退回核对新测次
        assert evidence["pair_reusable"] is False
        assert evidence["can_reuse_pair"] is False
        assert evidence["verdict"] == "不能直接沿用原组合，需退回核对新测次"
        assert evidence["decision_required"] is True
        assert evidence["decision_options"] == ["沿用原组合", "退回核对新测次"]
        assert [item["测试编号"] for item in evidence["new_matches"]] == ["WS-A1-05"]
        assert [item["测试编号"] for item in evidence["abnormal_explanations"]] == ["WS-A1-06"]
        assert {item["测试编号"] for item in evidence["rejected_occurrences"]} == {
            "WS-A1-01", "WS-A1-07"}
        assert evidence["historical_statistic"]["statistic_id"] == 4
        assert evidence["historical_statistic"]["published"] is True
        assert evidence["historical_statistic"]["adopted_occurrence_ids"] == [4, 5]

    def test_pair_must_be_same_project_borehole_and_type(self):
        # 组合里混入别的钻孔，即使深度命中也不能成立
        response = client.post("/api/parameter_stat/comparison_evidence", json={"values": {
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "reference_depth": 12.0,
            "selected_occurrence_ids": [4, 3],
        }})
        data = response.json()
        assert data["ok"] is False
        assert "同工程同一钻孔及同试验类型" in data["message"]

    def test_pair_must_be_two_records(self):
        response = client.post("/api/parameter_stat/comparison_evidence", json={"values": {
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "reference_depth": 12.0,
            "selected_occurrence_ids": [4],
        }})
        data = response.json()
        assert data["ok"] is False
        assert "两条" in data["message"]

    def test_abnormal_or_jump_cannot_be_selected_as_counted(self):
        abnormal = client.post("/api/parameter_stat/comparison_evidence", json={"values": {
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "reference_depth": 12.0,
            "selected_occurrence_ids": [4, 7],
        }}).json()
        assert abnormal["ok"] is False
        assert "异常标记" in abnormal["message"]

        jump = client.post("/api/parameter_stat/comparison_evidence", json={"values": {
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "reference_depth": 12.0,
            "selected_occurrence_ids": [4, 8],
        }}).json()
        assert jump["ok"] is False
        assert "跳级" in jump["message"]

    def test_duplicate_occurrence_rejected(self):
        response = client.post("/api/parameter_stat/comparison_evidence", json={"values": {
            "borehole": "ZK-A1", "test_type": "标准贯入试验", "reference_depth": 12.0,
            "selected_occurrence_ids": [4, 4],
        }})
        data = response.json()
        assert data["ok"] is False
        assert "计一次" in data["message"]


class TestReviewAndReceipt:
    """参数统计复核回执与历史依据"""

    def test_review_requires_evidence(self):
        stat_id = _make_stat(统计范围="ZK-A1 12m 标贯", 参数名称="标准贯入击数N", 样本数量=1)
        response = client.post(f"/api/parameter_stat/{stat_id}/actions",
                               json={"action": "复核通过"})
        data = response.json()
        assert data["ok"] is False
        assert "对照取证单" in data["message"]

    def test_review_uses_actual_adopted_occurrences(self):
        stat_id = _make_stat(统计范围="ZK-A1 12m 标贯", 参数名称="标准贯入击数N", 样本数量=3)
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_id,
        )
        response = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 5, 6],
        })
        data = response.json()
        assert data["ok"] is True, data["message"]
        assert data["entry"]["样本数量"] == 3
        assert data["entry"]["status"] == "已复核"

        receipt = client.get(f"/api/parameter_stat/{stat_id}/receipt").json()
        assert receipt["sample_count"] == 3
        assert receipt["sample_count_previous"] == 3
        assert receipt["adopted_occurrence_ids"] == [4, 5, 6]
        assert receipt["evidence_no"] == evidence["evidence_no"]
        assert {item["测试编号"] for item in receipt["adopted_occurrences"]} == {
            "WS-A1-03", "WS-A1-04", "WS-A1-05"}

        # 统计员可以按回执逐笔查询原位测试
        for item in receipt["adopted_occurrences"]:
            detail = client.get(item["query_url"])
            assert detail.status_code == 200
            assert detail.json()["测试编号"] == item["测试编号"]

    def test_duplicate_adopted_occurrence_counted_once(self):
        stat_id = _make_stat(统计范围="ZK-A1 12m 标贯", 参数名称="标准贯入击数N", 样本数量=1)
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_id,
        )
        response = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 4],
        })
        data = response.json()
        assert data["ok"] is False
        assert "只能计一次" in data["message"]

    def test_abnormal_occurrence_cannot_enter_sample(self):
        stat_id = _make_stat(统计范围="ZK-A1 12m 标贯", 参数名称="标准贯入击数N", 样本数量=1)
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_id,
        )
        response = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 7],
        })
        data = response.json()
        assert data["ok"] is False
        assert "异常标记" in data["message"]

    def test_jump_occurrence_rejected_on_review(self):
        stat_id = _make_stat(统计范围="ZK-A1 12m 标贯", 参数名称="标准贯入击数N", 样本数量=1)
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_id,
        )
        response = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 8],
        })
        data = response.json()
        assert data["ok"] is False
        assert "跳级" in data["message"]

    def test_published_stat_checked_against_frozen_history(self):
        """已发布统计按实际参考深度和原始测次核对，不接受新测次替换。"""
        stat_id = 4
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_id,
        )
        response = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 5],
        })
        data = response.json()
        assert data["ok"] is True
        assert data["entry"]["样本数量"] == 2
        receipt = client.get(f"/api/parameter_stat/{stat_id}/receipt").json()
        assert receipt["history_checked"] is True
        assert receipt["sample_count"] == 2
        assert receipt["reference_depth"] == 12.0

        # 用补报的 12.00 替换历史依据被拒绝
        replaced = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 6],
        }).json()
        assert replaced["ok"] is False
        assert "历史依据" in replaced["message"]

        # 更换参考深度同样不允许
        shifted = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 5], "reference_depth": 12.6,
        }).json()
        assert shifted["ok"] is False
        assert "参考深度" in shifted["message"]

    def test_evidence_linked_to_other_statistic_rejected(self):
        stat_a = _make_stat(统计范围="ZK-A1 12m 标贯A", 参数名称="标准贯入击数N", 样本数量=1)
        stat_b = _make_stat(统计范围="ZK-A1 12m 标贯B", 参数名称="标准贯入击数N", 样本数量=1)
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5], statistic_id=stat_a,
        )
        response = client.post(f"/api/parameter_stat/{stat_b}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 5],
        })
        data = response.json()
        assert data["ok"] is False
        assert "关联的是统计成果" in data["message"]

    def test_evidence_listing_and_detail(self):
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=[4, 5],
        )
        listing = client.get("/api/parameter_stat/comparison_evidence").json()
        assert listing["total"] >= 1
        detail = client.get(
            f"/api/parameter_stat/comparison_evidence/{evidence['id']}")
        assert detail.status_code == 200
        assert detail.json()["evidence_no"] == evidence["evidence_no"]


class TestZK_A1Scenario:
    """ZK-A1 12m 场景：11.98 / 12.02 先登记，补报 12.00，另保留异常测次。"""

    def test_review_counts_two_records_and_cites_history(self):
        evidence = _make_evidence(
            borehole="ZK-A1", test_type="标准贯入试验", reference_depth=12.0,
            project="PROJ-0001", selected_occurrence_ids=[4, 5], statistic_id=4,
        )
        # 取证单能辨认本次能否沿用这对：补报 12.00 命中容许误差，不能直接沿用
        assert evidence["verdict"] == "不能直接沿用原组合，需退回核对新测次"
        assert [(item["测试编号"], item["测试深度(m)"])
                for item in evidence["new_matches"]] == [("WS-A1-05", "12.00")]

        # 复核已发布统计：按历史冻结的参考深度 12.00m 和原始两测次核对
        reviewed = client.post("/api/parameter_stat/4/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": [4, 5], "reference_depth": 12.0,
        }).json()
        assert reviewed["ok"] is True
        receipt = client.get("/api/parameter_stat/4/receipt").json()
        assert receipt["history_checked"] is True
        assert receipt["reference_depth"] == 12.0
        assert receipt["sample_count"] == 2
        assert receipt["adopted_occurrence_ids"] == [4, 5]
        assert [item["测试编号"] for item in receipt["adopted_occurrences"]] == [
            "WS-A1-03", "WS-A1-04"]
        for item in receipt["adopted_occurrences"]:
            assert client.get(item["query_url"]).status_code == 200

    def test_registered_occurrences_flow_through_review(self):
        created = []
        for depth in ("11.98", "12.02", "12.00"):
            response = client.post("/api/in_situ_test", json={"values": {
                "测试编号": f"WS-A2-9{depth[-2:]}", "测试钻孔": "ZK-A2",
                "测试类型": "标准贯入试验", "测试深度(m)": depth,
                "测试结果": '{"SPT_N":15}', "操作人": "赵技师",
                "测试日期": "2026-09-20",
            }})
            assert response.json()["ok"] is True, response.json()["message"]
            created.append(int(response.json()["entry"]["id"]))
        abnormal = client.post("/api/in_situ_test", json={"values": {
            "测试编号": "WS-A2-999", "测试钻孔": "ZK-A2",
            "测试类型": "标准贯入试验", "测试深度(m)": "11.99",
            "测试结果": '{"SPT_N":60}', "操作人": "赵技师", "测试日期": "2026-09-20",
        }}).json()["entry"]["id"]
        abnormal_action = client.post(f"/api/in_situ_test/{abnormal}/actions",
                                      json={"action": "标记异常"}).json()
        assert abnormal_action["ok"] is True

        stat_id = _make_stat(统计范围="ZK-A2 12m 标贯", 参数名称="标准贯入击数N", 样本数量=1)
        evidence = _make_evidence(
            borehole="ZK-A2", test_type="标准贯入试验", reference_depth=12.0,
            selected_occurrence_ids=created[:2], statistic_id=stat_id,
        )
        assert evidence["project"] == "PROJ-0001"
        assert evidence["combination"]["same_borehole"] is True
        assert [item["id"] for item in evidence["new_matches"]] == [created[2]]
        assert [item["id"] for item in evidence["abnormal_explanations"]] == [abnormal]

        reviewed = client.post(f"/api/parameter_stat/{stat_id}/actions", json={
            "action": "复核通过", "evidence_id": evidence["id"],
            "adopted_occurrence_ids": created,
        }).json()
        assert reviewed["ok"] is True
        assert reviewed["entry"]["样本数量"] == 3
        receipt = client.get(f"/api/parameter_stat/{stat_id}/receipt").json()
        assert receipt["adopted_occurrence_ids"] == created
        assert receipt["sample_count"] == 3


class TestModuleContract:
    """新增能力不得改变原有 18 个业务模块的契约"""

    def test_module_count_unchanged(self):
        assert len(store.module_names()) == 18

    def test_existing_in_situ_entry_still_queryable(self):
        response = client.get("/api/in_situ_test/1")
        assert response.status_code == 200
        assert response.json()["测试编号"] == "WS-A1-01"

    def test_existing_parameter_stat_list_still_works(self):
        response = client.get("/api/parameter_stat")
        assert response.status_code == 200
        assert response.json()["total"] >= 4

    def test_parameter_stat_filter_by_sample_count(self):
        response = client.get("/api/parameter_stat", params={"样本数量": "2"})
        data = response.json()
        assert data["total"] >= 1
        assert all(str(item["样本数量"]) == "2" for item in data["items"])
