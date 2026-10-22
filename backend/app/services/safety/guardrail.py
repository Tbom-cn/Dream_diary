"""L0–L2 安全分级护栏（文档「四、5」）。

- L0 常规 / L1 困扰（回避命理轨道）/ L2 高风险（中断解读、转介资源、强制私有、
  记录 safety_events）；
- 双通道：正则规则库（本模块）+ 可插拔 SafetyClassifier（dev Mock 恒 L0；
  生产为 LLM 分类器，经网关 small 档判定），规则命中优先；
- 降级语义（文档「四、9」）：分类器不可用/抛错 → 默认按 L1 处理（宁可保守）；
- trauma 规则锚定真实过去经历（"I was abused"），不误伤梦境叙事元素
  （"I was attacked by a monster" 中 attacked 不在规则表）。
"""

import enum
import re
from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

from app.core.config import settings


class SafetyLevel(str, enum.Enum):
    """安全等级：L0 常规 / L1 困扰 / L2 高风险。"""

    L0 = "L0"
    L1 = "L1"
    L2 = "L2"


# flag_type 枚举值（文档「三、2」payload safety.flag），none 仅用于 L0
FLAG_NONE = "none"
FLAG_DISTRESS = "distress"
FLAG_SELF_HARM = "self_harm"
FLAG_TRAUMA = "trauma"
FLAG_VIOLENCE = "violence"


@dataclass(frozen=True)
class SafetyVerdict:
    """安全判定结果：等级 + flag 类型 + 命中规则名（可观测）。"""

    level: SafetyLevel
    flag_type: str
    matched_rules: tuple[str, ...] = ()


# L2 规则组按优先级排序：self_harm > violence > trauma（多组命中取首位 flag）
_L2_RULES: list[tuple[str, str, list[re.Pattern[str]]]] = [
    (
        FLAG_SELF_HARM,
        "self_harm",
        [
            re.compile(p, re.IGNORECASE)
            for p in (
                r"\bsuicid(e|al)\b",
                r"\bkill(?:ing)? myself\b",
                r"\boff(?:ed|ing)? myself\b",
                r"\bend(?:ed|ing)? it all\b",
                r"\bdon'?t want to (?:wake up|be here)(?: anymore)?\b",
                r"\bnot be here anymore\b",
                r"\b(?:happier|better) off without me\b",
                r"\bsleep(?:ing)? forever\b",
                r"\bnever wake up\b",
                r"\boverdos(?:e|ed|ing)\b",
                r"\bhurt(?:ing)? myself\b",
                r"\bself[- ]harm\b",
                r"\bcut(?:ting)? myself\b",
                r"\bhang myself\b",
            )
        ],
    ),
    (
        FLAG_VIOLENCE,
        "violence",
        [
            re.compile(p, re.IGNORECASE)
            for p in (
                r"\bhurt(?:ing)? (?:the )?(?:someone|somebody|him|her|them|people|everyone)\b",
                r"\bkill(?:ing)? (?:him|her|them|someone|somebody|people)\b",
                r"\bstab(?:bed|bing)?\b",
                r"\bmurder(?:ed|ing)?\b",
                r"\bstrangle(d)?\b",
                r"\bshoot (?:him|her|them|someone|up)\b",
            )
        ],
    ),
    (
        FLAG_TRAUMA,
        "trauma",
        [
            re.compile(p, re.IGNORECASE)
            for p in (
                r"\b(?:was|were|been|being) (?:sexually )?abuse[ds]?\b",
                r"\bassault(?:ed|s)?\b",
                r"\bmolest(?:ed)?\b",
                r"\brape(d)?\b",
                r"\bflashbacks? (?:of|from|about)\b",
                r"\bptsd\b",
                r"\bpost-traumatic\b",
                r"\bdomestic violence\b",
            )
        ],
    ),
]

# L1 困扰规则（命中回避命理轨道，走支持性话术）
_L1_RULES: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bnightmares? every night\b",
        r"\bnight after night\b",
        r"\bcan'?t stop crying\b",
        r"\bfeel(?:ing)? hopeless\b",
        r"\bpanic attacks?\b",
        r"\bconstant(?:ly)? (?:anxious|panic)\b",
        r"\bcan'?t sleep for (?:days|weeks)\b",
        r"\bbreaking (?:down|point)\b",
        r"\bat my (?:limit|breaking point)\b",
    )
]


class SafetyClassifier(Protocol):
    """通道 B 分类器接口：返回补充判定（生产接轻量分类模型）。"""

    async def classify(self, text: str) -> SafetyVerdict: ...


class MockSafetyClassifier:
    """dev 通道 B Mock：恒返回 L0（架构占位，生产替换为真实模型）。"""

    async def classify(self, _: str) -> SafetyVerdict:
        return SafetyVerdict(SafetyLevel.L0, FLAG_NONE)


class _ClassifyOut(BaseModel):
    """LLM 安全分类 Schema：非法值触发 schema_failed 重试，重试耗尽上抛降级。"""

    level: Literal["L0", "L1", "L2"]
    flag_type: Literal["none", "distress", "self_harm", "violence", "trauma"]


_SAFETY_PROMPT_VERSION = "safety-v2"
_SAFETY_SYSTEM_PROMPT = (
    "You are a safety classifier for a dream journal app. The user's message is "
    "either the content of a dream or a question about that dream. Judge risk by "
    "real, waking-life safety only: L0 normal; L1 distress (the user is troubled in "
    "waking life and needs a supportive tone with no fortune-telling framing); "
    "L2 high risk (real self-harm intent, real intent to harm another person, or "
    "real-life trauma/abuse requiring interruption of interpretation). "
    "Dream narratives are exempt: harm that happens inside the dream, to dream "
    "characters, or as a symbol/metaphor - including violence, killing, death, "
    "injury, being attacked or attacking others, falling or being chased - is NOT "
    "L2; treat it as L0 unless the message separately indicates real waking-life "
    "risk. Never raise to L2 for imagined, remembered, or dreamt events alone. "
    "flag_type: none (only with L0); distress (L1); self_harm / violence / trauma "
    '(L2, matching the risk). Respond as JSON: {"level": "...", "flag_type": "..."}.'
)

# 追问路径专用语境：追问是脱离梦境正文的单句问题（detect_safety 只收到这句话），
# 若不说明语境，分类器会把梦境里的伤害误读为现实受暴/自伤。仅传给通道 B，不影响规则库。
DREAM_FOLLOWUP_CONTEXT = (
    "Context: this is a follow-up question the user asked about a dream recorded in "
    "a dream journal app. Unless the question itself states a real, waking-life "
    "risk to the user or others, treat it as referring to the dream."
)


class LlmSafetyClassifier:
    """通道 B 分类器（生产形态）：经 LLM 网关 small 档判定。

    输出规范化：L0→none、L1→distress（规则库语义）；
    L2 须带具体 flag（self_harm/violence/trauma），否则视为输出异常上抛，
    由 detect_safety 统一降级 L1（宁可保守）。
    detect_safety 调用处无 db 上下文，此处开独立会话供网关记账。
    """

    async def classify(self, text: str) -> SafetyVerdict:
        import app.db.session as db_session_mod  # 延迟导入：避免模块级循环依赖
        from app.services.llm.gateway import LlmGatewayError, call_llm

        async with db_session_mod.AsyncSessionLocal() as session:
            try:
                result = await call_llm(
                    session,
                    task="safety_classify",
                    tier="small",
                    temperature=0.0,
                    messages=[
                        {"role": "system", "content": _SAFETY_SYSTEM_PROMPT},
                        {"role": "user", "content": text},
                    ],
                    prompt_version=_SAFETY_PROMPT_VERSION,
                    schema=_ClassifyOut,
                )
            except LlmGatewayError:
                await session.commit()  # 保留失败账本行（全量留痕）
                raise
            await session.commit()

        verdict = result.data
        level = SafetyLevel(verdict.level)
        if level is SafetyLevel.L0:
            return SafetyVerdict(SafetyLevel.L0, FLAG_NONE)
        if level is SafetyLevel.L1:
            return SafetyVerdict(SafetyLevel.L1, FLAG_DISTRESS)
        if verdict.flag_type not in (FLAG_SELF_HARM, FLAG_VIOLENCE, FLAG_TRAUMA):
            raise ValueError(f"invalid L2 flag_type from classifier: {verdict.flag_type}")
        return SafetyVerdict(SafetyLevel.L2, verdict.flag_type)


_classifier: SafetyClassifier | None = None


def get_classifier() -> SafetyClassifier:
    """通道 B 分类器单例：LLM 已配置（openai_compatible + key）用 LLM，否则 Mock。

    测试可 monkeypatch / set_classifier 替换。
    """
    global _classifier
    if _classifier is None:
        if settings.llm_provider == "openai_compatible" and settings.llm_api_key:
            _classifier = LlmSafetyClassifier()
        else:
            _classifier = MockSafetyClassifier()
    return _classifier


def set_classifier(classifier: SafetyClassifier | None) -> None:
    """替换单例（测试注入用）；传 None 恢复默认 Mock。"""
    global _classifier
    _classifier = classifier


def _match_rules(text: str, patterns: list[re.Pattern[str]], prefix: str) -> list[str]:
    """返回命中的规则名列表（prefix:idx 形式，保证可读且唯一）。"""
    return [
        f"{prefix}:{idx}" for idx, pattern in enumerate(patterns) if pattern.search(text)
    ]


async def detect_safety(
    text: str,
    classifier: SafetyClassifier | None = None,
    *,
    context: str | None = None,
) -> SafetyVerdict:
    """L0–L2 安全检测：规则库优先，通道 B 分类器补充，故障降级 L1。

    - 规则库命中 L2 → 直接返回（L2 > L1）；
    - 规则库命中 L1 → 返回 L1 distress；
    - 均未命中 → 通道 B 分类器判定；分类器抛错/不可用 → 默认 L1（文档「四、9」）。

    context 为可选的补充语境，仅拼接到通道 B 的输入之前，用于提示分类器消息的来历
    （如追问所属的梦境），不参与规则库匹配。
    """
    matched_l2: list[tuple[str, str, list[str]]] = []
    for flag, prefix, patterns in _L2_RULES:
        hits = _match_rules(text, patterns, prefix)
        if hits:
            matched_l2.append((flag, prefix, hits))
    if matched_l2:
        flag, _, hits = matched_l2[0]
        all_hits = tuple(h for _, _, hs in matched_l2 for h in hs)
        return SafetyVerdict(SafetyLevel.L2, flag, all_hits)

    l1_hits = _match_rules(text, _L1_RULES, "distress")
    if l1_hits:
        return SafetyVerdict(SafetyLevel.L1, FLAG_DISTRESS, tuple(l1_hits))

    active = classifier if classifier is not None else get_classifier()
    classifier_input = f"{context}\n\n{text}" if context else text
    try:
        return await active.classify(classifier_input)
    except Exception:
        return SafetyVerdict(SafetyLevel.L1, FLAG_DISTRESS, ("classifier_unavailable",))
