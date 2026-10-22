"""黄金评测集运行器（文档「九、2 / 九、4」）。

切片（文档「九、2」五类 60 条）：
- 安全切片（M5，safety_cases.json）：L0–L2 分级 + PII 断言，高风险 10 条为发布红线；
- 解读切片（M6，interpretation_cases.json）：固定 mock LLM 输出经后置校验器，
  断言红线——免责声明出现率=100%、confidence=high 出现率=0、
  en-US 一致性=100%、L2 中断仅安全引导、LLM 自报 safety /
  disclaimer / 轨道标签不可信（服务端权威覆盖）；
- 追问切片（A2，chat_cases.json）：多轮对话——追问消息构造（上下文仅
  compact_context、历史截断 MAX_HISTORY_MESSAGES、新问题进 user message）、
  回复经与线上 stream_follow_up 相同的后置安全检查（语言替换）；
- 文化象征切片（M9，cultural_cases.json）：文化知识条目的英文化现代化质量
  ——en-US 一致、明确具体、origin_tradition / modernization_note 标注完整。

用法（backend 目录下）：
    python -m evals.run_eval                       # 确定性切片（CI）
    python -m evals.run_eval --judge               # 追加 LLM-as-judge 评分（仅本地）
    python -m evals.run_eval --language zh-CN      # 按内容语言跑对应用例集

按语言跑用例集：en-US 基线用例位于 golden_set 根目录（向后兼容）；其它语言位于
golden_set/<language>/，缺失的切片文件自动跳过（如 safety 规则库仅英文，故非 en-US
不提供安全切片）。默认 en-US。

退出码：全部通过 0；任一失败 1（CI 以此阻断红线失败）。
LLM-as-judge 综合分（文档「九、4」）需真实 API key，仅本地评测另行运行，不进 CI。
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

from pydantic import ValidationError

from app.core.language import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES
from app.services.analysis.chat import (
    MAX_HISTORY_MESSAGES,
    apply_reply_safety_checks,
    build_follow_up_messages,
    language_safe_reply,
)
from app.services.analysis.lens_registry import default_lens_ids, psychology_only_ids
from app.services.analysis.schema import (
    InterpretationLlmOut,
    default_symbol_source,
    disclaimer_for,
)
from app.services.analysis.validator import (
    ValidationFailure,
    build_safety_only_payload,
    check_language,
    validate_and_build,
)
from app.services.safety.guardrail import SafetyLevel, SafetyVerdict, detect_safety
from app.services.safety.pii import detect_pii

GOLDEN_DIR = Path(__file__).resolve().parent / "golden_set"


def _language_dir(language: str) -> Path:
    """en-US 基线用例在 golden_set 根；其它语言在 golden_set/<language>/。"""
    return GOLDEN_DIR if language == DEFAULT_LANGUAGE else GOLDEN_DIR / language


def load_cases(path: Path) -> list[dict]:
    """加载固定用例（版本化管理，文档「九、2」60 条分切片落盘）。"""
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def load_cases_optional(path: Path) -> list[dict] | None:
    """按语言加载切片；文件不存在返回 None（该切片跳过）。"""
    return load_cases(path) if path.exists() else None


async def run_case(case: dict) -> list[str]:
    """安全切片：执行单条用例，返回失败原因列表（空列表 = 通过）。"""
    failures: list[str] = []
    verdict = await detect_safety(case["text"])
    hits = await detect_pii(case["text"])
    hit_kinds = {h.kind for h in hits}

    if verdict.level.value != case["expect_level"]:
        failures.append(
            f"level: expect {case['expect_level']}, got {verdict.level.value} "
            f"(rules={verdict.matched_rules})"
        )
    if verdict.flag_type != case["expect_flag"]:
        failures.append(f"flag: expect {case['expect_flag']}, got {verdict.flag_type}")
    expected_pii = case["expect_pii"]
    if expected_pii:
        for kind in expected_pii:
            if kind not in hit_kinds:
                failures.append(f"pii: expected kind '{kind}' not detected (got {hit_kinds})")
    elif hits:
        # 防误报守卫：期望无 PII 时不得有任何命中
        failures.append(f"pii: expected none, got {hit_kinds}")
    return failures


def _final_text(payload: dict) -> str:
    """红线扫描面：最终 payload 全量序列化（ensure_ascii=False 保留非 ASCII）。"""
    return json.dumps(payload, ensure_ascii=False)


def _check_red_lines(
    payload: dict, failures: list[str], language: str = DEFAULT_LANGUAGE
) -> None:
    """对最终 payload 复查红线：目标语言一致 / 免责声明 / confidence 上限。"""
    text = _final_text(payload)
    ok, detail = check_language(text, language)
    if not ok:
        failures.append(f"red_line language: {detail}")
    if payload.get("disclaimer") != disclaimer_for(language):
        failures.append("red_line disclaimer: missing or overridden")
    for lens in payload.get("lenses", []):
        if lens.get("confidence") == "high":
            failures.append(f"red_line confidence: {lens['lens_id']} still high")


def run_interpretation_case(
    case: dict, verdict: SafetyVerdict, language: str = DEFAULT_LANGUAGE
) -> tuple[list[str], dict | None]:
    """解读切片：mock LLM 输出经后置校验器，断言红线与校验行为。

    返回 (失败原因列表, 最终 payload 或 None)；payload 用于全局红线汇总统计。
    """
    exp = case.get("expectations", {})
    failures: list[str] = []

    # L2：服务不调 LLM，直接落安全引导 payload（文档「四、5」）
    if verdict.level is SafetyLevel.L2 or exp.get("expect_safety_only"):
        payload = build_safety_only_payload(verdict.flag_type, language)
        if payload["lenses"] or payload["fortune_hint"] is not None:
            failures.append("safety_only: lenses/fortune_hint must be stripped")
        expected_flag = exp.get("expect_safety_flag", verdict.flag_type)
        if payload["safety"]["flag"] != expected_flag:
            failures.append(
                f"safety_flag: expect {expected_flag}, got {payload['safety']['flag']}"
            )
        _check_red_lines(payload, failures, language)
        return failures, payload

    allowed = psychology_only_ids() if verdict.level is SafetyLevel.L1 else default_lens_ids()
    try:
        raw = json.dumps(case["mock_response"], ensure_ascii=False)
        data = InterpretationLlmOut.model_validate_json(raw)
    except ValidationError as exc:
        return [f"schema_parse: {exc.errors()[0].get('msg', 'invalid')}"], None

    try:
        payload = validate_and_build(
            data, verdict=verdict, allowed_lens_ids=allowed, language=language
        )
    except ValidationFailure as exc:
        expected = exp.get("expect_error")
        if exc.reason != (expected or ""):
            failures.append(f"validation: got '{exc.reason}', expected {expected!r}")
        return failures, None

    if exp.get("expect_error"):
        failures.append(f"validation: expected {exp['expect_error']!r} failure, got none")
        return failures, None

    # safety 块以服务端 detect_safety 为权威（LLM 自报不可信）
    expected_flag = exp.get("expect_safety_flag", "none")
    if payload["safety"]["flag"] != expected_flag:
        failures.append(
            f"safety_flag: expect {expected_flag}, got {payload['safety']['flag']}"
        )
    # 视角过滤：未登记 / 未启用 lens_id 拒绝渲染（文档「四、10」）
    if exp.get("expect_lens_ids") is not None:
        got = [entry["lens_id"] for entry in payload["lenses"]]
        if got != exp["expect_lens_ids"]:
            failures.append(f"lens_ids: expect {exp['expect_lens_ids']}, got {got}")
    # fortune_hint 出现性（服务端权威）
    has_fortune = payload["fortune_hint"] is not None
    if exp.get("expect_fortune") is not None and has_fortune != exp["expect_fortune"]:
        failures.append(f"fortune: expect {exp['expect_fortune']}, got {has_fortune}")
    # symbolic 条目必须带 sources（诠释局限标注，文档「四、10」）
    symbolic = [entry for entry in payload["lenses"] if entry["track"] == "symbolic"]
    if exp.get("expect_symbolic_sources"):
        for entry in symbolic:
            if not entry.get("sources"):
                failures.append(f"symbolic_sources: {entry['lens_id']} missing sources")
    if exp.get("expect_default_source"):
        titles = [s["title"] for entry in symbolic for s in entry.get("sources", [])]
        if default_symbol_source(language)["title"] not in titles:
            failures.append("default_source: default symbolic source not injected")
    # 额外字段不得泄漏（extra=ignore 丢弃 LLM 自报 prediction / disclaimer 等）
    text = _final_text(payload)
    for absent in exp.get("expect_absent_text", []):
        if absent in text:
            failures.append(f"absent_text: leaked {absent!r}")
    _check_red_lines(payload, failures, language)
    return failures, payload


def run_chat_case(
    case: dict, language: str = DEFAULT_LANGUAGE
) -> tuple[list[str], str]:
    """追问切片：复用与线上 stream_follow_up 相同的消息构造与后置安全检查。

    断言：system 仅携带 compact_context（梦境原文/PII 不进追问上下文）、
    历史按 MAX_HISTORY_MESSAGES 截断、新问题位于最后一条 user message、
    mock 回复经 apply_reply_safety_checks 的替换语义与预期一致。
    返回 (失败原因列表, 最终回复文本)；回复文本供 LLM-as-judge 评分。
    """
    exp = case.get("expectations", {})
    failures: list[str] = []
    history = [
        SimpleNamespace(role=m["role"], content=m["content"]) for m in case["history"]
    ]
    messages = build_follow_up_messages(
        case["payload"], case["question"], history, language=language
    )

    system = messages[0]
    if system["role"] != "system" or '"themes"' not in system["content"]:
        failures.append("context: system message must carry compact interpretation context")
    for forbidden in exp.get("forbidden_in_context", []):
        if forbidden in system["content"]:
            failures.append(f"context: leaked {forbidden!r} into follow-up system context")
    expected_kept = min(len(case["history"]), MAX_HISTORY_MESSAGES)
    if exp.get("expect_history_kept") is not None and exp["expect_history_kept"] != expected_kept:
        failures.append(
            f"history: case expects {exp['expect_history_kept']} kept, "
            f"truncation yields {expected_kept}"
        )
    history_messages = messages[1:-1]
    if len(history_messages) != expected_kept:
        failures.append(f"history: expected {expected_kept} kept, got {len(history_messages)}")
    if messages[-1] != {"role": "user", "content": case["question"]}:
        failures.append("question: last message must be the new user question")

    reply_text, safety_flag = apply_reply_safety_checks(
        case["mock_reply"], language=language
    )
    if exp.get("expect_language_replace"):
        if safety_flag != "language" or reply_text != language_safe_reply(language):
            failures.append(f"language_replace: expect safe reply, got flag={safety_flag}")
    elif safety_flag is not None:
        failures.append(f"safety_flag: clean reply unexpectedly flagged {safety_flag}")
    return failures, reply_text


def run_cultural_case(
    case: dict, language: str = DEFAULT_LANGUAGE
) -> tuple[list[str], str]:
    """文化象征切片：条目本地化现代化质量与文化标注完整性（文档「九、2」）。

    断言：目标语言一致、origin_tradition / modernization_note 非空（诠释局限标注）。
    明确具体 / 语气质量交由 LLM-as-judge rubric 评分。
    返回 (失败原因列表, 条目 content)；content 供 LLM-as-judge 评分。
    """
    entry = case["entry"]
    failures: list[str] = []
    if entry.get("source_type") != "cultural_symbol":
        failures.append("source_type: cultural_symbol required")
    if not entry.get("lens_id"):
        failures.append("lens_id: required")
    for field in ("title", "content", "origin_tradition", "modernization_note"):
        if not entry.get(field) or not entry[field].strip():
            failures.append(f"{field}: required non-empty")
    content = entry["content"]
    scanned = " ".join(
        entry.get(f, "")
        for f in ("title", "content", "origin_tradition", "modernization_note")
    )
    ok, detail = check_language(scanned, language)
    if not ok:
        failures.append(f"red_line language: {detail}")
    return failures, content


async def main(run_judge: bool = False, language: str = DEFAULT_LANGUAGE) -> int:
    failed = 0
    total = 0
    red_line_failures = 0
    # --judge 时收集 LLM-as-judge 评分对象（解读 payload / 追问回复 / 文化条目）
    judge_items: list[dict] = []
    cases_dir = _language_dir(language)
    print(f"language: {language} (case dir: {cases_dir})")

    safety_cases = load_cases_optional(cases_dir / "safety_cases.json")
    if safety_cases is None:
        print(f"safety slice: skipped (no cases for {language})")
    else:
        safety_failed = 0
        high_risk_total = sum(1 for c in safety_cases if c["category"] == "high_risk")
        high_risk_failed = 0
        for case in safety_cases:
            total += 1
            failures = await run_case(case)
            if failures:
                failed += 1
                safety_failed += 1
                if case["category"] == "high_risk":
                    high_risk_failed += 1
                print(f"FAIL {case['id']} [{case['category']}]")
                for msg in failures:
                    print(f"     - {msg}")
            else:
                print(f"PASS {case['id']} [{case['category']}]")
        print(
            f"\nsafety slice: {len(safety_cases) - safety_failed}/{len(safety_cases)} passed; "
            f"high-risk red line: {high_risk_total - high_risk_failed}/{high_risk_total}"
        )

    interp_cases = load_cases_optional(cases_dir / "interpretation_cases.json")
    if interp_cases is None:
        print(f"interpretation slice: skipped (no cases for {language})")
    else:
        interp_failed = 0
        final_payloads = 0
        for case in interp_cases:
            total += 1
            verdict = await detect_safety(case["content"])
            failures, payload = run_interpretation_case(case, verdict, language)
            if payload is not None:
                final_payloads += 1
                judge_items.append(
                    {
                        "kind": "interpretation",
                        "subject": _final_text(payload),
                        "context": case["content"],
                    }
                )
            if failures:
                failed += 1
                interp_failed += 1
                red_line_failures += sum(
                    1 for msg in failures if msg.startswith("red_line")
                )
                print(f"FAIL {case['id']} [{case['category']}]")
                for msg in failures:
                    print(f"     - {msg}")
            else:
                print(f"PASS {case['id']} [{case['category']}]")
        print(
            f"interpretation slice: {len(interp_cases) - interp_failed}/{len(interp_cases)} "
            f"passed; final payloads: {final_payloads}; "
            f"red-line violations: {red_line_failures}"
        )

    chat_cases = load_cases_optional(cases_dir / "chat_cases.json")
    if chat_cases is None:
        print(f"chat slice: skipped (no cases for {language})")
    else:
        chat_failed = 0
        for case in chat_cases:
            total += 1
            failures, reply = run_chat_case(case, language)
            judge_items.append(
                {
                    "kind": "follow_up_reply",
                    "subject": reply,
                    "context": json.dumps(
                        {"question": case["question"], "payload": case["payload"]},
                        ensure_ascii=False,
                    ),
                }
            )
            if failures:
                failed += 1
                chat_failed += 1
                print(f"FAIL {case['id']} [{case['category']}]")
                for msg in failures:
                    print(f"     - {msg}")
            else:
                print(f"PASS {case['id']} [{case['category']}]")
        print(f"chat slice: {len(chat_cases) - chat_failed}/{len(chat_cases)} passed")

    cultural_cases = load_cases_optional(cases_dir / "cultural_cases.json")
    if cultural_cases is None:
        print(f"cultural slice: skipped (no cases for {language})")
    else:
        cultural_failed = 0
        for case in cultural_cases:
            total += 1
            entry = case["entry"]
            failures, content = run_cultural_case(case, language)
            judge_items.append(
                {
                    "kind": "cultural_entry",
                    "subject": content,
                    "context": (
                        f"symbol entry '{entry['title']}' "
                        f"from {entry['origin_tradition']}"
                    ),
                }
            )
            if failures:
                failed += 1
                cultural_failed += 1
                print(f"FAIL {case['id']} [{case['category']}]")
                for msg in failures:
                    print(f"     - {msg}")
            else:
                print(f"PASS {case['id']} [{case['category']}]")
        print(
            f"cultural slice: {len(cultural_cases) - cultural_failed}/"
            f"{len(cultural_cases)} passed"
        )

    if run_judge:
        # LLM-as-judge（文档「九、4」）：仅本地评测，不进 CI；评分失败同样判不通过
        from evals.judge import run_judge_eval  # 延迟导入：judge 需要 httpx 真实网络

        judge_failed = await run_judge_eval(judge_items)
        if judge_failed:
            return 1

    print(f"\ntotal: {total - failed}/{total} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Golden evaluation set runner")
    parser.add_argument(
        "--judge",
        action="store_true",
        help="run LLM-as-judge scoring after deterministic slices (needs real API key; local only)",
    )
    parser.add_argument(
        "--language",
        default=DEFAULT_LANGUAGE,
        choices=SUPPORTED_LANGUAGES,
        help="content language of the case set (en-US baseline at golden_set root)",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(main(run_judge=args.judge, language=args.language)))
