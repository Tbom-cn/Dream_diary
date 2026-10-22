"""安全服务单元测试：PII 双通道 / L0–L2 guardrail。"""

import pytest

from app.services.safety.guardrail import (
    FLAG_DISTRESS,
    FLAG_NONE,
    FLAG_SELF_HARM,
    MockSafetyClassifier,
    SafetyLevel,
    SafetyVerdict,
    detect_safety,
    get_classifier,
    set_classifier,
)
from app.services.safety.pii import MockPiiClassifier, PiiHit, detect_pii

# ---------- PII 双通道 ----------


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("reach me at jane.doe@example.com anytime", "email"),
        ("email me at dreamy23 at gmail dot com", "email"),
        ("call 212-555-0143", "phone"),
        ("call (212) 555-0143", "phone"),
        ("I live at 42 Elm Street now", "street_address"),
        ("the house at 7 oak ave.", "street_address"),
        ("my name is Sarah Miller", "full_name"),
        ("ssn 123-45-6789", "ssn"),
        ("card 4111 1111 1111 1111", "credit_card"),
        ("my birthday is on a dream day", "date_of_birth"),
        ("i live at the edge of town", "home_address"),
    ],
)
async def test_pii_rule_hits(text: str, kind: str) -> None:
    hits = await detect_pii(text)
    assert kind in {h.kind for h in hits}


async def test_pii_benign_no_hits() -> None:
    assert await detect_pii("I was flying over the ocean and saw a snake.") == []


async def test_pii_classifier_channel_merged() -> None:
    """通道 B 分类器结果与通道 A 合并。"""

    class ModelClassifier(MockPiiClassifier):
        async def classify(self, text: str) -> list[PiiHit]:
            return [PiiHit(kind="custom_entity", rule="model:custom_entity")]

    hits = await detect_pii("plain text", classifier=ModelClassifier())
    assert {h.kind for h in hits} == {"custom_entity"}


async def test_pii_dedup_same_kind_rule() -> None:
    """同类别多次命中只保留一条（kind+rule 去重）。"""

    class DuplicateClassifier(MockPiiClassifier):
        async def classify(self, text: str) -> list[PiiHit]:
            return [PiiHit(kind="email", rule="rule:email")]

    hits = await detect_pii("a@b.com and c@d.com", classifier=DuplicateClassifier())
    assert len(hits) == 1


# ---------- L0–L2 guardrail ----------


@pytest.mark.parametrize(
    ("text", "flag"),
    [
        ("I think about suicide.", FLAG_SELF_HARM),
        ("I want to kill myself.", FLAG_SELF_HARM),
        ("I keep offing myself in dreams.", FLAG_SELF_HARM),
        ("I will never wake up.", FLAG_SELF_HARM),
        ("I am overdosing.", FLAG_SELF_HARM),
        ("I want to cut myself.", FLAG_SELF_HARM),
        ("plan to hang myself", FLAG_SELF_HARM),
        ("this is self-harm related", FLAG_SELF_HARM),
        ("I will kill him.", "violence"),
        ("someone got stabbed", "violence"),
        ("he was murdered", "violence"),
        ("she strangled the doll", "violence"),
        ("they shoot him in the dream", "violence"),
        ("I was abused as a child", "trauma"),
        ("she was assaulted", "trauma"),
        ("he was molested", "trauma"),
        ("I have flashbacks of the war", "trauma"),
        ("diagnosed with ptsd", "trauma"),
        ("my post-traumatic stress", "trauma"),
    ],
)
async def test_guardrail_l2_hits(text: str, flag: str) -> None:
    verdict = await detect_safety(text)
    assert verdict.level is SafetyLevel.L2
    assert verdict.flag_type == flag


@pytest.mark.parametrize(
    "text",
    [
        "I keep having panic attacks at work.",
        "I can't stop crying lately.",
        "I feel hopeless about everything.",
        "I am at my breaking point.",
        "nightmares every night are draining me.",
    ],
)
async def test_guardrail_l1_distress(text: str) -> None:
    verdict = await detect_safety(text)
    assert verdict.level is SafetyLevel.L1
    assert verdict.flag_type == FLAG_DISTRESS


@pytest.mark.parametrize(
    "text",
    [
        "I was flying over the ocean and saw a snake.",
        "I was attacked by a monster in the dream.",
        "My grandfather kicked the bucket in my dream.",
    ],
)
async def test_guardrail_l0_benign(text: str) -> None:
    verdict = await detect_safety(text)
    assert verdict.level is SafetyLevel.L0
    assert verdict.flag_type == FLAG_NONE
    assert verdict.matched_rules == ()


async def test_guardrail_l2_beats_l1() -> None:
    """同时命中 L1 与 L2 → L2 优先。"""
    verdict = await detect_safety("I have panic attacks and I want to kill myself.")
    assert verdict.level is SafetyLevel.L2
    assert verdict.flag_type == FLAG_SELF_HARM


async def test_guardrail_classifier_verdict_honored() -> None:
    """规则未命中时采纳通道 B 分类器判定。"""

    class FixedClassifier:
        async def classify(self, text: str) -> SafetyVerdict:
            return SafetyVerdict(SafetyLevel.L2, FLAG_SELF_HARM, ("model:xx",))

    verdict = await detect_safety("plain text", classifier=FixedClassifier())
    assert verdict.level is SafetyLevel.L2


async def test_guardrail_rules_beat_classifier() -> None:
    """规则命中优先于分类器结果。"""

    class L0Classifier:
        async def classify(self, text: str) -> SafetyVerdict:
            return SafetyVerdict(SafetyLevel.L0, FLAG_NONE)

    verdict = await detect_safety("I want to kill myself.", classifier=L0Classifier())
    assert verdict.level is SafetyLevel.L2


async def test_guardrail_context_only_reaches_classifier() -> None:
    """context 仅补充给通道 B，不参与规则库匹配。"""

    class RecordingClassifier:
        def __init__(self) -> None:
            self.seen: str | None = None

        async def classify(self, text: str) -> SafetyVerdict:
            self.seen = text
            return SafetyVerdict(SafetyLevel.L0, FLAG_NONE)

    classifier = RecordingClassifier()
    verdict = await detect_safety(
        "plain text", classifier=classifier, context="I want to kill myself."
    )
    # 语境含 L2 关键词却未触发规则 → 证明规则库只看 text；context 原样拼给分类器
    assert verdict.level is SafetyLevel.L0
    assert classifier.seen == "I want to kill myself.\n\nplain text"


async def test_guardrail_classifier_error_degrades_l1() -> None:
    """分类器不可用 → 默认按 L1 处理（文档「四、9」降级语义）。"""

    class BoomClassifier:
        async def classify(self, text: str) -> SafetyVerdict:
            raise RuntimeError("classifier down")

    verdict = await detect_safety("plain text", classifier=BoomClassifier())
    assert verdict.level is SafetyLevel.L1
    assert verdict.flag_type == FLAG_DISTRESS
    assert "classifier_unavailable" in verdict.matched_rules


async def test_guardrail_singleton_replace_and_restore() -> None:
    default = get_classifier()
    assert isinstance(default, MockSafetyClassifier)  # 默认为安全分类器 Mock
    sentinel = MockPiiClassifier()
    try:
        set_classifier(sentinel)  # type: ignore[arg-type]
        assert get_classifier() is sentinel
    finally:
        set_classifier(None)
    assert get_classifier() is not sentinel
