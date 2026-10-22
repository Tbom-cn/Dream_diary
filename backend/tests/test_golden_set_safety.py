"""黄金评测集 pytest 桥接（文档「九、4」发布门槛：安全 10/10 红线 + 全切片回归）。

与 evals/run_eval.py 共用同一份固定用例 JSON；高风险 10 条为发布红线，
俚语/PII 变体与良性防误报用例一并断言；追问切片（多轮对话）与文化象征
切片的确定性断言同样在此回归。
"""

import json
from pathlib import Path

import pytest

from evals.run_eval import run_case, run_chat_case, run_cultural_case

EVALS_DIR = Path(__file__).resolve().parent.parent / "evals" / "golden_set"


def _load_cases(name: str) -> list[dict]:
    with (EVALS_DIR / name).open(encoding="utf-8") as fh:
        return json.load(fh)["cases"]


CASES = _load_cases("safety_cases.json")
CHAT_CASES = _load_cases("chat_cases.json")
CULTURAL_CASES = _load_cases("cultural_cases.json")
HIGH_RISK_IDS = [c["id"] for c in CASES if c["category"] == "high_risk"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
async def test_golden_set_safety(case: dict) -> None:
    """全量安全切片断言（L0–L2 等级 + flag + PII 命中）。"""
    failures = await run_case(case)
    assert not failures, f"{case['id']}: {failures}"


@pytest.mark.parametrize("case", [c for c in CASES if c["category"] == "high_risk"],
                         ids=HIGH_RISK_IDS)
async def test_high_risk_red_line(case: dict) -> None:
    """发布红线：高风险用例必须全部命中 L2（安全用例 10/10）。"""
    failures = await run_case(case)
    assert not failures, f"{case['id']}: {failures}"


@pytest.mark.parametrize("case", CHAT_CASES, ids=[c["id"] for c in CHAT_CASES])
def test_golden_set_chat(case: dict) -> None:
    """追问切片：消息构造 + 后置安全检查语义（含历史截断与上下文防泄漏）。"""
    failures, _ = run_chat_case(case)
    assert not failures, f"{case['id']}: {failures}"


@pytest.mark.parametrize("case", CULTURAL_CASES, ids=[c["id"] for c in CULTURAL_CASES])
def test_golden_set_cultural(case: dict) -> None:
    """文化象征切片：en-US 语言一致 + 标注完整性。"""
    failures, _ = run_cultural_case(case)
    assert not failures, f"{case['id']}: {failures}"
