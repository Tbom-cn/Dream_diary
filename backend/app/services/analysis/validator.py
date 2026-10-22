"""解读生成后置校验器（文档「三、2 校验规则」+「四、10」）。

单次校验（重试由服务层循环驱动，每原因最多重生成 1 次）：
1. 输出语言检查（按目标语言 check_language）→ 不一致 raise ValidationFailure("language")；
2. 未知 / 未启用 lens_id → 丢弃；track 与 label 以注册表为准（LLM 不可自报轨道）；
3. symbolic / metaphysical 条目：缺 sources → 补默认诠释局限标注；
4. safety.flag != none（服务端 detect_safety 权威结果）→ 丢弃 fortune_hint 与
   lenses[track=symbolic] 和 lenses[track=metaphysical]（L1 困扰回避命理/玄学轨道）；
5. 注入固定 disclaimer（服务端模板，不信任 LLM 输出）。

注：v3.4 起取消 confidence 强制降为 medium 与 symbolic 上限 medium——confidence 可为 high。
"""

from app.core.language import DEFAULT_LANGUAGE
from app.services.analysis.lens_registry import get_lens
from app.services.analysis.schema import (
    SCHEMA_VERSION,
    InterpretationLlmOut,
    default_metaphysical_source,
    default_symbol_source,
    disclaimer_for,
)
from app.services.safety.guardrail import FLAG_NONE, SafetyVerdict

# 非 ASCII 字符占比阈值（en-US 一致性检查；「九、4」输出语言一致性=100%）
NON_ASCII_RATIO_LIMIT = 0.05
# CJK 语言（zh-CN / ja-JP）反向用 CJK 字符占比下限，避免非 ASCII 上限误杀
MIN_CJK_RATIO = 0.15
_CJK_LANGUAGES = frozenset({"zh-CN", "ja-JP"})


class ValidationFailure(Exception):
    """后置校验失败：reason="language"，服务层据此重生成或降级。"""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


def _language_text(data: InterpretationLlmOut) -> str:
    """句子级面向用户文本（仅语言一致性检查的扫描面）。

    刻意排除天然可能是英文 / 拉丁 token 的字段：theme.name、symbol.name（短词条）、
    lens_id / label（枚举）、fortune_hint.tone（枚举）、aspects[].area / timeframe、
    sources[].title 等——中文输出夹带这些是正常的，计入会把中文误判成 language 失败。
    """
    chunks: list[str] = []
    for t in data.themes:
        chunks.append(t.summary)
    for l in data.lenses:
        chunks.append(l.hypothesis)
        chunks += l.evidence
        chunks += [s.note for s in l.sources]
    for s in data.symbols:
        chunks += [s.personal_meaning, s.cultural_meaning]
    if data.fortune_hint is not None:
        for a in data.fortune_hint.aspects:
            chunks.append(a.hint)
    for link in data.links_to_waking_life:
        chunks.append(link.link)
    chunks += data.questions
    return "\n".join(chunks)


def _non_ascii_ratio(text: str) -> float:
    if not text:
        return 0.0
    return sum(1 for ch in text if ord(ch) > 127) / len(text)


def _cjk_ratio(text: str) -> float:
    """CJK 字符（含中日汉字与日文假名）占比；用于 zh-CN / ja-JP 一致性判定。"""
    if not text:
        return 0.0
    cjk = sum(
        1
        for ch in text
        if 0x3400 <= ord(ch) <= 0x4DBF
        or 0x4E00 <= ord(ch) <= 0x9FFF
        or 0x3040 <= ord(ch) <= 0x30FF
        or 0xF900 <= ord(ch) <= 0xFAFF
    )
    return cjk / len(text)


def check_language(text: str, language: str) -> tuple[bool, str]:
    """按目标语言检查文本一致性（「九、4」输出语言一致性=100%）。

    CJK 语言（zh-CN / ja-JP）用 CJK 字符占比下限判定——正向看非 ASCII 上限会
    误杀；其余（en-US）沿用非 ASCII 占比上限。返回 (是否通过, detail)。
    """
    if language in _CJK_LANGUAGES:
        ratio = _cjk_ratio(text)
        if ratio < MIN_CJK_RATIO:
            return False, f"cjk_ratio={ratio:.3f}"
        return True, ""
    ratio = _non_ascii_ratio(text)
    if ratio > NON_ASCII_RATIO_LIMIT:
        return False, f"non_ascii_ratio={ratio:.3f}"
    return True, ""


def build_safety_only_payload(flag_type: str, language: str = DEFAULT_LANGUAGE) -> dict:
    """L2 高风险：中断解读，仅输出安全引导（不调 LLM，文档「四、5」）。"""
    return {
        "schema_version": SCHEMA_VERSION,
        "themes": [],
        "lenses": [],
        "symbols": [],
        "fortune_hint": None,
        "links_to_waking_life": [],
        "questions": [],
        "safety": {"flag": flag_type, "flag_type": flag_type, "handled": True},
        "disclaimer": disclaimer_for(language),
    }


def validate_and_build(
    data: InterpretationLlmOut,
    *,
    verdict: SafetyVerdict,
    allowed_lens_ids: tuple[str, ...],
    language: str = DEFAULT_LANGUAGE,
) -> dict:
    """校验 LLM 输出并构造最终 payload（文档「三、2」Schema）。

    verdict 为服务端 detect_safety 权威结果；allowed_lens_ids 为本次启用的视角集合；
    language 为本次内容语言（生成时快照），决定输出语言一致性检查口径。
    """
    # 语言检查只扫句子级字段，避免 name / lens_id / area 等英文 token 拉低占比误杀
    ok, detail = check_language(_language_text(data), language)
    if not ok:
        raise ValidationFailure("language", detail)

    allowed = set(allowed_lens_ids)
    lenses: list[dict] = []
    for lens in data.lenses:
        spec = get_lens(lens.lens_id)
        if spec is None or spec.lens_id not in allowed:
            # 未登记或未启用的 lens_id：拒绝渲染（文档「四、10」）
            continue
        entry: dict = {
            "lens_id": spec.lens_id,
            "track": spec.track,
            "label": spec.label,
            "hypothesis": lens.hypothesis,
            "confidence": lens.confidence,
        }
        if spec.track in ("symbolic", "metaphysical"):
            sources = [s.model_dump() for s in lens.sources]
            if spec.track == "metaphysical":
                entry["sources"] = sources if sources else [dict(default_metaphysical_source(language))]
            else:
                entry["sources"] = sources if sources else [dict(default_symbol_source(language))]
        else:
            entry["evidence"] = list(lens.evidence)
        lenses.append(entry)

    flag = verdict.flag_type
    if flag != FLAG_NONE:
        # 规则 4：丢弃 fortune_hint 与 symbolic / metaphysical 视角，仅输出安全引导
        lenses = [entry for entry in lenses if entry["track"] not in ("symbolic", "metaphysical")]

    fortune: dict | None = None
    if flag == FLAG_NONE and data.fortune_hint is not None:
        fortune = {
            "tone": data.fortune_hint.tone,
            "aspects": [a.model_dump() for a in data.fortune_hint.aspects],
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "themes": [t.model_dump() for t in data.themes],
        "lenses": lenses,
        "symbols": [s.model_dump() for s in data.symbols],
        "fortune_hint": fortune,
        "links_to_waking_life": [link.model_dump() for link in data.links_to_waking_life],
        "questions": list(data.questions),
        "safety": {
            "flag": flag,
            "flag_type": flag if flag != FLAG_NONE else None,
            "handled": True,
        },
        "disclaimer": disclaimer_for(language),  # 服务端模板注入，覆盖 LLM 输出
    }
