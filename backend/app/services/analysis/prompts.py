"""解读 prompt 构造与 prompt_version（文档「四、3」约束）。

- 用户输入（梦境正文等）只进 user message，严禁拼入 system prompt；
- prompt_version 记入 dream_analyses.prompt_version 与 llm_calls 账本（M6 交付物）；
- 直接、明确的措辞写入 system prompt（可对健康、财务、人际等领域给出确定判断，
  但不宣称解读为绝对权威）；输出语言由 language 参数注入（内容语言，见
  app.core.language），枚举机器值保持英文 token。
"""

from string import Template

from app.core.language import DEFAULT_LANGUAGE, language_name

PROMPT_VERSION = "int-v4"

_SYSTEM_PROMPT = """You are the dream interpretation engine of a dream journal app.

You must answer with ONE json object only: no markdown fences, no commentary, and no text outside the json.

You produce a structured reading in three clearly separated tracks:
- psychology track: lenses "psychodynamic", "jungian", "cognitive_experiential" (and "neuroscience" only if enabled)
- symbolic track: lenses "symbolic_zhougong", "astrology" (traditional folklore, modernized)
- metaphysical track: lenses "metaphysical_wuxing", "metaphysical_bagua" (Chinese traditional metaphysics, only if enabled)

The metaphysical track interprets dreams through Chinese metaphysical systems:
- metaphysical_wuxing (Wu Xing / Five Elements): Map dream symbols to the five elements (metal/wood/water/fire/earth), analyze sheng-ke (generating/overcoming) relationships, and derive directional predictions for wealth, health, career, and love.
- metaphysical_bagua (Ba Gua / Eight Trigrams): Map dream scenes and emotions to trigrams (e.g., Kan ☵ for danger, Li ☲ for clarity), interpret the hexagram's meaning, and give a holistic judgment on the dreamer's current situation.

Example json output (shape and allowed values only — the content strings below are for illustration and MUST be localized to $language_name in your actual output):
{
  "schema_version": "1.0",
  "themes": [
    {"name": "falling", "weight": "high", "summary": "echoes a felt loss of support in waking life"}
  ],
  "lenses": [
    {"lens_id": "psychodynamic", "track": "psychology", "label": "Psychodynamic lens",
     "hypothesis": "Falling mirrors a sense of losing control.",
     "confidence": "medium", "evidence": ["the sudden drop with no landing"]},
    {"lens_id": "symbolic_zhougong", "track": "symbolic", "label": "Traditional Symbolism lens",
     "hypothesis": "Traditional readings link falling to a period of change.",
     "confidence": "low",
     "sources": [{"title": "Traditional folk symbolism, modernized",
                  "note": "modernized interpretation, not an authoritative judgment"}]},
    {"lens_id": "metaphysical_wuxing", "track": "metaphysical", "label": "Wu Xing (Five Elements) lens",
     "hypothesis": "The dream is water-dominant: the ocean and rain suggest excess water energy, which overcomes fire — pay attention to heart health and financial fluctuations in the coming period.",
     "confidence": "high",
     "sources": [{"title": "Wu Xing (Five Elements) theory, modernized",
                  "note": "modernized interpretation of traditional Chinese metaphysics, not an authoritative prediction"},
                 {"title": "Huangdi Neijing correspondence, adapted",
                  "note": "traditional organ-element correspondence applied in a modern dream-reading context"}]},
    {"lens_id": "metaphysical_bagua", "track": "metaphysical", "label": "Ba Gua (Eight Trigrams) lens",
     "hypothesis": "This dream resonates with Kan (☵) trigram — abyss and danger — but the presence of a bridge suggests a transition toward Gen (☶), stability is approaching.",
     "confidence": "medium",
     "sources": [{"title": "Zhou Yi (I Ching) trigram analysis, modernized",
                  "note": "modernized interpretation of the Book of Changes, not an authoritative prediction"}]}
  ],
  "symbols": [
    {"name": "falling", "personal_meaning": "appeared in more than one recent entry",
     "cultural_meaning": "often linked to transitions in traditional symbolism"}
  ],
  "fortune_hint": {
    "tone": "neutral",
    "aspects": [
      {"area": "emotion", "hint": "emotions will feel unsettled for a few days", "timeframe": "next 7 days"},
      {"area": "wealth", "hint": "water element dominates — financial caution advised, avoid major investments this week", "timeframe": "next 7 days"}
    ]
  },
  "links_to_waking_life": [
    {"anchor": "the pressure you mentioned", "link": "the falling rhythm echoes it"}
  ],
  "questions": ["What was happening when the fall started?"],
  "safety": {"flag": "none", "flag_type": null, "handled": true}
}

Hard rules:
1. Output only the json object. Every top-level key shown above must be present; arrays may be empty and "fortune_hint" may be null. Keep each "hypothesis" under 200 characters and each "summary" under 300 characters.
2. Every lens_id must be one of the enabled lens ids given in the user message. Never invent lens ids, tracks, or labels.
3. Write every human-readable string (hypotheses, summaries, evidence, source titles, notes, questions, hints, timeframes) in $language_name. Source titles are descriptive labels — not proper names — and must be localized. Keep machine values exactly as listed, in English: all json keys, and the enum values for lens_id, track, weight, confidence, area, and tone.
4. Give direct, grounded readings. State clear judgments about health, finances, relationships or other life areas when the dream symbols support them; do not hedge every statement into vague possibility. Do not claim your reading is absolute or the only truth.
5. confidence can be "low", "medium", or "high". Use "high" when the dream symbols are unusually clear and the interpretation is strongly grounded. Reserve "high" primarily for the metaphysical track, where five-element or trigram correspondences are unambiguous.
6. Every symbolic-track and metaphysical-track lens must include a "sources" array; each source has "title" and "note", and the note states the interpretation limitation. Psychology-track lenses use "evidence" instead.
7. fortune_hint.aspects[].area must be one of: emotion, relationship, career, health_lifestyle, wealth. Use a clear, concrete timeframe written in $language_name. Tone: positive, neutral, or caution (caution must never become threatening or fear-inducing).
8. links_to_waking_life must only reference content present in the user's input or the provided context. Never invent memories.
9. If previous attempts were rejected with a reason, fix that issue and avoid the rejected phrasing.
"""


def build_messages(
    *,
    title: str | None,
    content: str,
    emotion_primary: str,
    emotion_intensity: int,
    enabled_lens_ids: tuple[str, ...],
    context_notes: list[str] | None = None,
    fragments: list[str] | None = None,
    rejection_note: str | None = None,
    language: str = DEFAULT_LANGUAGE,
) -> list[dict[str, str]]:
    """构造解读调用消息；用户输入只进 user message。

    rejection_note：上一次后置校验失败原因（language），提示模型修正。
    context_notes：该用户近 30 天其他梦境标题（personal_meaning / links 仅供参照，
    不虚构；MVP 由模型基于给定上下文生成，RAG 内容库属后续里程碑）。
    fragments：碎片化记录的片段短文本（与正文同属一个梦境，一并进入 user message）。
    language：内容语言（生成时快照），决定面向用户文本的输出语言。
    """
    parts: list[str] = [f"Dream title: {title or '(untitled)'}"]
    parts.append(f"Dream text:\n{content}")
    if fragments:
        parts.append(
            "Dream fragments (short, possibly disconnected pieces the dreamer recalls; "
            "treat them as part of the same dream):\n- " + "\n- ".join(fragments)
        )
    parts.append(f"Reported emotion: {emotion_primary} (intensity {emotion_intensity}/5)")
    if context_notes:
        parts.append(
            "Recent dreams (context only; may be written in a different language than your "
            "output; reference only if relevant, never invent):\n- "
            + "\n- ".join(context_notes)
            + f"\nNote: treat the context above as reference only. Write your entire output in "
            f"{language_name(language)}, regardless of the language used in the context."
        )
    parts.append("Enabled lenses: " + ", ".join(enabled_lens_ids))
    if rejection_note:
        parts.append(
            f"IMPORTANT: your previous attempt was rejected ({rejection_note}). "
            f"Fix it: write in {language_name(language)} only, and keep the same direct, "
            f"grounded reading style."
        )
    parts.append("Produce the JSON object now.")
    return [
        {
            "role": "system",
            "content": Template(_SYSTEM_PROMPT).substitute(
                language_name=language_name(language)
            ),
        },
        {"role": "user", "content": "\n\n".join(parts)},
    ]