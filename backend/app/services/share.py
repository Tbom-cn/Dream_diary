"""分享卡片服务（里程碑 8）。

职责：
- 生成 ≥128bit 熵的分享 token（secrets.token_urlsafe(24) ≈ 192bit）；
- 生成卡片两行文案：第一行 teaser（标题优先，其次首个关键词，再回退情绪化占位），
  第二行 punchline（LLM 基于「标题 + 全部关键词」生成一句冲突感强的暴击句）；
  两行都只含标题/关键词，绝不携带正文；
- 以 SVG 模板 + resvg-py 渲染 1200×630 PNG（适配 OG 图尺寸），
  背景随 emotion_primary 切换。

技术偏差说明：文档「五、2」卡片渲染选型为 Satori(JS) + resvg-js，因运行时为
Python 且系统无 Node.js，改为等价管线：Python SVG 模板 → resvg-py → PNG。
输出物一致（1200×630 PNG）；生产若引入 Node 渲染服务，仅需替换 render_card_png。
"""

import hashlib
import logging
import secrets
import uuid
from datetime import date
from urllib.parse import urlparse
from xml.sax.saxutils import escape

import resvg_py
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.language import DEFAULT_LANGUAGE, normalize_language
from app.models.dream import Dream, Emotion
from app.services.storage import public_url_for, save_object

logger = logging.getLogger(__name__)

# ---- 情绪配色：每种情绪一组 (渐变起, 渐变止) ----
_EMOTION_GRADIENTS: dict[Emotion, tuple[str, str]] = {
    Emotion.happy: ("#F59E0B", "#B45309"),
    Emotion.calm: ("#10B981", "#047857"),
    Emotion.confused: ("#6366F1", "#4338CA"),
    Emotion.anxious: ("#F97316", "#C2410C"),
    Emotion.sad: ("#3B82F6", "#1D4ED8"),
    Emotion.angry: ("#EF4444", "#B91C1C"),
    Emotion.fearful: ("#8B5CF6", "#6D28D9"),
    Emotion.surreal: ("#D946EF", "#A21CAF"),
    Emotion.excited: ("#FBBF24", "#D97706"),
    Emotion.grateful: ("#F472B6", "#BE185D"),
    Emotion.loved: ("#FB7185", "#BE123C"),
    Emotion.proud: ("#A78BFA", "#6D28D9"),
    Emotion.lonely: ("#60A5FA", "#1E40AF"),
    Emotion.helpless: ("#94A3B8", "#475569"),
    Emotion.guilty: ("#A16207", "#713F12"),
    Emotion.disgusted: ("#84CC16", "#4D7C0F"),
    Emotion.ashamed: ("#F9A8D4", "#9D174D"),
    Emotion.jealous: ("#34D399", "#047857"),
    Emotion.surprised: ("#FACC15", "#A16207"),
    Emotion.numb: ("#9CA3AF", "#4B5563"),
    Emotion.awe: ("#22D3EE", "#0E7490"),
    Emotion.curious: ("#2DD4BF", "#0F766E"),
    Emotion.detached: ("#818CF8", "#3730A3"),
    Emotion.determined: ("#F87171", "#991B1B"),
}

# 无关键词/标题时的情绪化占位文案（按内容语言多版本；en-US 为默认回退）
_EMOTION_FILLER: dict[str, dict[Emotion, str]] = {
    "en-US": {
        Emotion.happy: "something joyful",
        Emotion.calm: "something peaceful",
        Emotion.confused: "something confusing",
        Emotion.anxious: "something unsettling",
        Emotion.sad: "something melancholic",
        Emotion.angry: "something intense",
        Emotion.fearful: "something frightening",
        Emotion.surreal: "something surreal",
        Emotion.excited: "something thrilling",
        Emotion.grateful: "something heartwarming",
        Emotion.loved: "something tender",
        Emotion.proud: "something accomplished",
        Emotion.lonely: "something lonely",
        Emotion.helpless: "something overwhelming",
        Emotion.guilty: "something weighing on me",
        Emotion.disgusted: "something revolting",
        Emotion.ashamed: "something embarrassing",
        Emotion.jealous: "something envious",
        Emotion.surprised: "something unexpected",
        Emotion.numb: "something hollow",
        Emotion.awe: "something awe-inspiring",
        Emotion.curious: "something intriguing",
        Emotion.detached: "something distant",
        Emotion.determined: "something resolute",
    },
    "zh-CN": {
        Emotion.happy: "某个快乐的片段",
        Emotion.calm: "某个平静的片段",
        Emotion.confused: "某个令人困惑的片段",
        Emotion.anxious: "某个令人不安的片段",
        Emotion.sad: "某个忧伤的片段",
        Emotion.angry: "某个激烈的片段",
        Emotion.fearful: "某个可怕的片段",
        Emotion.surreal: "某个超现实的片段",
        Emotion.excited: "某个令人兴奋的片段",
        Emotion.grateful: "某个温暖的片段",
        Emotion.loved: "某个被爱的片段",
        Emotion.proud: "某个自豪的片段",
        Emotion.lonely: "某个孤独的片段",
        Emotion.helpless: "某个无助的片段",
        Emotion.guilty: "某个内疚的片段",
        Emotion.disgusted: "某个令人厌恶的片段",
        Emotion.ashamed: "某个羞愧的片段",
        Emotion.jealous: "某个嫉妒的片段",
        Emotion.surprised: "某个意外的片段",
        Emotion.numb: "某个麻木的片段",
        Emotion.awe: "某个令人敬畏的片段",
        Emotion.curious: "某个好奇的片段",
        Emotion.detached: "某个疏离的片段",
        Emotion.determined: "某个坚定的片段",
    },
    "ja-JP": {
        Emotion.happy: "何か嬉しいこと",
        Emotion.calm: "何か穏やかなこと",
        Emotion.confused: "何か戸惑うこと",
        Emotion.anxious: "何か不安なこと",
        Emotion.sad: "何か悲しいこと",
        Emotion.angry: "何か激しいこと",
        Emotion.fearful: "何か恐ろしいこと",
        Emotion.surreal: "何か不思議なこと",
        Emotion.excited: "何かわくわくすること",
        Emotion.grateful: "何か心温まること",
        Emotion.loved: "何か愛おしいこと",
        Emotion.proud: "何か誇らしいこと",
        Emotion.lonely: "何か寂しいこと",
        Emotion.helpless: "何か無力なこと",
        Emotion.guilty: "何か後ろめたいこと",
        Emotion.disgusted: "何か嫌なこと",
        Emotion.ashamed: "何か恥ずかしいこと",
        Emotion.jealous: "何か嫉妬すること",
        Emotion.surprised: "何か意外なこと",
        Emotion.numb: "何か虚ろなこと",
        Emotion.awe: "何か畏敬の念を抱くこと",
        Emotion.curious: "何か気になること",
        Emotion.detached: "何か遠いこと",
        Emotion.determined: "何か決意すること",
    },
}

# 情绪枚举的展示名（机器值 emotion_primary 始终是英文 token，展示才本地化）
_EMOTION_LABELS: dict[str, dict[Emotion, str]] = {
    "en-US": {e: e.value.capitalize() for e in Emotion},
    "zh-CN": {
        Emotion.happy: "快乐",
        Emotion.calm: "平静",
        Emotion.confused: "困惑",
        Emotion.anxious: "焦虑",
        Emotion.sad: "悲伤",
        Emotion.angry: "愤怒",
        Emotion.fearful: "恐惧",
        Emotion.surreal: "超现实",
        Emotion.excited: "兴奋",
        Emotion.grateful: "感激",
        Emotion.loved: "被爱",
        Emotion.proud: "自豪",
        Emotion.lonely: "孤独",
        Emotion.helpless: "无助",
        Emotion.guilty: "内疚",
        Emotion.disgusted: "厌恶",
        Emotion.ashamed: "羞愧",
        Emotion.jealous: "嫉妒",
        Emotion.surprised: "惊讶",
        Emotion.numb: "麻木",
        Emotion.awe: "敬畏",
        Emotion.curious: "好奇",
        Emotion.detached: "疏离",
        Emotion.determined: "坚定",
    },
    "ja-JP": {
        Emotion.happy: "嬉しい",
        Emotion.calm: "穏やか",
        Emotion.confused: "困惑",
        Emotion.anxious: "不安",
        Emotion.sad: "悲しい",
        Emotion.angry: "怒り",
        Emotion.fearful: "恐れ",
        Emotion.surreal: "不思議",
        Emotion.excited: "興奮",
        Emotion.grateful: "感謝",
        Emotion.loved: "愛されている",
        Emotion.proud: "誇り",
        Emotion.lonely: "孤独",
        Emotion.helpless: "無力感",
        Emotion.guilty: "罪悪感",
        Emotion.disgusted: "嫌悪",
        Emotion.ashamed: "恥ずかしさ",
        Emotion.jealous: "嫉妬",
        Emotion.surprised: "驚き",
        Emotion.numb: "麻痺",
        Emotion.awe: "畏敬",
        Emotion.curious: "好奇心",
        Emotion.detached: "疎外感",
        Emotion.determined: "決意",
    },
}

# teaser 模板（{keyword} 为关键词/标题/情绪占位）
_TEASER_TEMPLATES: dict[str, str] = {
    "en-US": "Last night I dreamed about {keyword}...",
    "zh-CN": "昨夜，我梦见了{keyword}…",
    "ja-JP": "昨夜、{keyword}の夢を見ました…",
}

# 落地页服务端固定文案（非 LLM 输出，必须按语言出多版本）
_LANDING_STRINGS: dict[str, dict[str, str]] = {
    "en-US": {
        "shared_dream": "A shared dream",
        "chip": "{emotion} · intensity {intensity}/5",
        "cta": "Record your own dreams",
        "date": "Dream from {date}",
        "not_found_title": "Dream not available",
        "not_found_heading": "This dream isn't available",
        "not_found_body": "The link may have been removed by its author.",
    },
    "zh-CN": {
        "shared_dream": "一个被分享的梦",
        "chip": "{emotion} · 强度 {intensity}/5",
        "cta": "记录你自己的梦",
        "date": "{date} 的梦",
        "not_found_title": "梦境不可用",
        "not_found_heading": "这个梦暂时无法查看",
        "not_found_body": "该链接可能已被作者移除。",
    },
    "ja-JP": {
        "shared_dream": "シェアされた夢",
        "chip": "{emotion} · 強度 {intensity}/5",
        "cta": "自分の夢を記録する",
        "date": "{date} の夢",
        "not_found_title": "夢を表示できません",
        "not_found_heading": "この夢は表示できません",
        "not_found_body": "このリンクは作成者によって削除された可能性があります。",
    },
}

_TEASER_MAX_CHARS = 90

# CJK 语言：折行按字符而非空格（中文/日文无词间空格）
_CJK_LANGUAGES = ("zh-CN", "ja-JP")


def emotion_label(emotion: Emotion, language: str = DEFAULT_LANGUAGE) -> str:
    """情绪展示名（本地化）；未知语言/情绪回退英文。"""
    table = _EMOTION_LABELS.get(normalize_language(language), _EMOTION_LABELS[DEFAULT_LANGUAGE])
    return table.get(emotion, emotion.value.capitalize())


def share_strings(language: str = DEFAULT_LANGUAGE) -> dict[str, str]:
    """落地页固定文案；未登记语言回退 en-US。"""
    return _LANDING_STRINGS.get(
        normalize_language(language), _LANDING_STRINGS[DEFAULT_LANGUAGE]
    )


def generate_share_token() -> str:
    """URL 安全随机 token（~192bit 熵，32 字符）。"""
    return secrets.token_urlsafe(24)


def build_teaser(dream: Dream, language: str = DEFAULT_LANGUAGE) -> str:
    """卡片第一行 teaser：优先标题，回退首个关键词，再回退情绪化占位；不含正文。

    模板与占位文案按内容语言本地化（en-US 默认），保证「生成时是什么语言，
    分享出去就是什么语言」。
    """
    lang = normalize_language(language)
    tag_names = [t.name for t in dream.tags if t.name]
    if dream.title and dream.title.strip():
        keyword = dream.title.strip()
    elif tag_names:
        keyword = tag_names[0]
    else:
        try:
            emotion = Emotion(dream.emotion_primary)
        except ValueError:
            emotion = Emotion.surreal
        keyword = _EMOTION_FILLER.get(lang, _EMOTION_FILLER[DEFAULT_LANGUAGE])[emotion]
    template = _TEASER_TEMPLATES.get(lang, _TEASER_TEMPLATES[DEFAULT_LANGUAGE])
    teaser = template.format(keyword=keyword)
    if len(teaser) > _TEASER_MAX_CHARS:
        teaser = teaser[: _TEASER_MAX_CHARS - 3] + "..."
    return teaser


# 第二行「暴击句」的 prompt 版本与上限（与 llm_calls.prompt_version 对账）
_PUNCHLINE_PROMPT_VERSION = "share-punchline-v1"
_PUNCHLINE_MAX_CHARS = 60

# 暴击句 system prompt：只吃标题 + 关键词（正文永不喂入），风格夸张但守安全红线。
_PUNCHLINE_SYSTEM_PROMPT = (
    "You write ONE punchy hook line for a dream journal's share card, using only "
    "the dream's title and tags (the body is never provided). Write a single "
    "sentence in the same language as the input fields. Make it dramatic, "
    "high-contrast and shareable -- humorous, teasing, or eerie is all welcome. "
    "Hard rules: no real names or private data, no hashtags, no quotation marks, no explanation. "
    "Keep it under 60 characters. "
    'Respond as JSON: {"punchline": "..."}'
)


class _PunchlineOut(BaseModel):
    """LLM 暴击句 Schema：网关按此校验，格式不符触发 schema_failed 重试。"""

    punchline: str


def build_material_fingerprint(dream: Dream, language: str = DEFAULT_LANGUAGE) -> str:
    """暴击句素材指纹：内容语言 + 标题 + 全部关键词。

    指纹不变 → 复用已生成的暴击句；素材变化 → 重新调用 LLM（按素材缓存策略）。
    """
    lang = normalize_language(language)
    title = (dream.title or "").strip()
    tag_names = sorted(t.name for t in dream.tags if t.name)
    raw = "\x1f".join([lang, title, *tag_names])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_render_fingerprint(
    dream: Dream,
    occurred_on: date,
    language: str = DEFAULT_LANGUAGE,
    punchline: str | None = None,
) -> str:
    """卡片图素材指纹：覆盖 render_card_svg 的全部输入。

    比暴击句指纹（仅语言/标题/关键词）更全：还纳入影响版式的情绪、强度、
    落款日期、暴击句本身，以及页脚站点域名（FRONTEND_BASE_URL 变更时同样
    重渲染）。指纹不变即可复用已渲染的 PNG、跳过 resvg 转码；
    素材或暴击句变化（后台抽标签、标题 PII 掩码、编辑）才重渲染。
    前缀 render-v2 便于未来调整口径时整体失效。
    """
    lang = normalize_language(language)
    title = (dream.title or "").strip()
    tag_names = sorted(t.name for t in dream.tags if t.name)
    emotion = dream.emotion_primary
    emotion_token = emotion.value if isinstance(emotion, Emotion) else str(emotion or "")
    raw = "\x1f".join(
        [
            "render-v2",
            lang,
            title,
            *tag_names,
            emotion_token,
            str(dream.emotion_intensity),
            occurred_on.isoformat(),
            punchline or "",
            _site_domain(),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def build_punchline(
    db: AsyncSession,
    dream: Dream,
    language: str = DEFAULT_LANGUAGE,
    user_id: uuid.UUID | None = None,
) -> str | None:
    """卡片第二行暴击句：LLM 基于「标题 + 全部关键词」生成一句冲突感强的话。

    只喂标题与关键词（绝不喂正文），按内容语言出同语言文案；LLM 全部候选耗尽
    时返回 None，由调用方降级为「只渲染第一行」，卡片仍可正常生成。
    """
    if not settings.share_punchline_enabled:
        return None
    from app.services.llm.gateway import LlmGatewayError, call_llm

    lang = normalize_language(language)
    title = (dream.title or "").strip()
    tag_names = [t.name for t in dream.tags if t.name]
    if not title and not tag_names:
        return None
    try:
        result = await call_llm(
            db,
            task="share_punchline",
            tier="small",
            temperature=0.9,
            messages=[
                {"role": "system", "content": _PUNCHLINE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"language: {lang}\n"
                        f"title: {title or '(none)'}\n"
                        f"tags: {', '.join(tag_names) or '(none)'}"
                    ),
                },
            ],
            prompt_version=_PUNCHLINE_PROMPT_VERSION,
            schema=_PunchlineOut,
            user_id=user_id,
            dream_id=dream.id,
        )
    except LlmGatewayError:
        logger.exception("share punchline failed, degrading to teaser only: %s", dream.id)
        return None
    text = result.data.punchline.strip()
    if len(text) > _PUNCHLINE_MAX_CHARS:
        text = text[: _PUNCHLINE_MAX_CHARS - 1].rstrip() + "…"
    return text or None


def _wrap_text(
    text: str, max_chars: int, max_lines: int, language: str = DEFAULT_LANGUAGE
) -> list[str]:
    """按字符数折行；英文按空格断词，中文/日文按字符断行，超出最大行数时末行加省略号。"""
    if normalize_language(language) in _CJK_LANGUAGES:
        lines = [text[i : i + max_chars] for i in range(0, len(text), max_chars)]
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = lines[-1][: max_chars - 3] + "..."
        return lines

    words = text.split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars and current:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break
        else:
            current = candidate
    else:
        if current:
            lines.append(current)
    if len(lines) == max_lines and " ".join(lines) != text:
        lines[-1] = lines[-1][: max_chars - 3].rstrip() + "..."
    return lines


def _line_capacity(language: str, font_px: int, usable_width: int = 1000) -> int:
    """单行可容纳字符数：CJK 按 1em/字，拉丁按约 0.52em/字（保守估计）。

    复用 _wrap_text 的 CJK/拉丁分支，避免中文长标题在 1200px 画布上溢出右边界。
    """
    per_char = font_px if normalize_language(language) in _CJK_LANGUAGES else font_px * 0.52
    return max(int(usable_width / per_char), 1)


# 卡片字体栈：仓库不内置字体文件，resvg 只能用宿主系统已装字体。
# 拉丁优先 Segoe UI/Arial，CJK 回退 Noto Sans CJK SC（生产容器由 api.Dockerfile 安装）。
_FONT_STACK = "'Segoe UI', Arial, 'Noto Sans CJK SC', 'Noto Sans SC', sans-serif"
# 暴击句用更圆润可爱的字体：拉丁 Comic Sans MS，中文回退圆体；
# 若宿主未装这些字体，则由末尾的通用族兜底（不会渲染成空白）。
_CUTE_FONT_STACK = (
    "'Comic Sans MS', 'Chalkboard SE', 'YouYuan', '幼圆', "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif"
)


def _site_domain() -> str:
    """卡片页脚展示的站点域名：取 FRONTEND_BASE_URL 的 host（含端口）。

    与落地页 CTA 复用同一配置，避免页脚硬编码域名与实际部署站点不一致；
    解析失败或配置为空时返回空串（页脚只显示日期）。
    """
    raw = (settings.frontend_base_url or "").strip()
    if not raw:
        return ""
    return urlparse(raw).netloc or raw.rstrip("/")


def render_card_svg(
    dream: Dream,
    occurred_on: date,
    language: str = DEFAULT_LANGUAGE,
    punchline: str | None = None,
) -> str:
    """按情绪渲染 1200×630 分享卡 SVG（OG 图尺寸）；文案按内容语言快照本地化。

    两行结构：第一行 teaser（字号 52，行距 64，首行基线 238），第二行 LLM 暴击句
    （字号 44，行距 58，两侧以双引号包裹）；无暴击句（LLM 失败 / 无可素材）时
    只渲染第一行，版式保持一致。
    """
    lang = normalize_language(language)
    try:
        emotion = Emotion(dream.emotion_primary)
    except ValueError:
        emotion = Emotion.surreal
    color_from, color_to = _EMOTION_GRADIENTS[emotion]

    teaser_lines = _wrap_text(
        escape(build_teaser(dream, lang)),
        max_chars=_line_capacity(lang, 52),
        max_lines=2,
        language=lang,
    )
    # 暴击句两侧补双引号后再折行，引号计入每行容量
    punch_text = f"\u201c{punchline}\u201d" if punchline else ""
    punch_lines = (
        _wrap_text(
            escape(punch_text),
            max_chars=_line_capacity(lang, 44),
            max_lines=2,
            language=lang,
        )
        if punch_text
        else []
    )

    # 纵向节奏：teaser 紧跟 brand，punch 紧随 teaser 之后（间距 8px）
    teaser_first = 238
    punch_first = teaser_first + len(teaser_lines) * 64 + 8
    tspans = "".join(
        f'<text x="100" y="{teaser_first + i * 64}" class="teaser">{line}</text>'
        for i, line in enumerate(teaser_lines)
    )
    pspans = "".join(
        f'<text x="100" y="{punch_first + i * 58}" class="punch">{line}</text>'
        for i, line in enumerate(punch_lines)
    )

    # 情绪 chip：宽度随文案长度自适应，文字相对 chip 水平居中
    emotion_text = emotion_label(emotion, lang)
    chip_font, chip_pad = 26, 34
    chip_text_w = (
        len(emotion_text) * chip_font
        if lang in _CJK_LANGUAGES
        else len(emotion_text) * chip_font * 0.55
    )
    chip_w = round(chip_text_w + chip_pad * 2)
    chip_y, chip_h = 470, 56
    chip_cy = chip_y + chip_h / 2
    intensity_dots = "".join(
        f'<circle cx="{1020 + i * 26}" cy="{chip_cy}" r="7" fill="{"#FFFFFF" if i < dream.emotion_intensity else "#FFFFFF55"}" />'
        for i in range(5)
    )

    # 页脚：日期 + 站点域名（域名取自 FRONTEND_BASE_URL，未配置时只显示日期）
    site_domain = _site_domain()
    footer_meta = (
        f"{occurred_on.isoformat()} · {escape(site_domain)}"
        if site_domain
        else occurred_on.isoformat()
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{color_from}"/>
      <stop offset="100%" stop-color="{color_to}"/>
    </linearGradient>
  </defs>
  <style>
    .brand {{ font: 600 42px {_FONT_STACK}; fill: #FFFFFF; }}
    .teaser {{ font: 600 52px {_FONT_STACK}; fill: #FFFFFF; }}
    .punch {{ font: 700 44px {_CUTE_FONT_STACK}; fill: #FFFFFF; }}
    .meta {{ font: 400 26px {_FONT_STACK}; fill: #FFFFFFCC; }}
    .chip {{ font: 600 {chip_font}px {_FONT_STACK}; fill: #FFFFFF; }}
  </style>
  <rect width="1200" height="630" rx="0" fill="url(#bg)"/>
  <text x="100" y="108" class="brand">🌙 Dream Diary</text>
  {tspans}
  {pspans}
  <g>
    <rect x="100" y="{chip_y}" width="{chip_w}" height="{chip_h}" rx="{chip_h // 2}" fill="#FFFFFF22" stroke="#FFFFFF55" stroke-width="1"/>
    <text x="{round(100 + chip_w / 2)}" y="{round(chip_cy + chip_font * 0.35)}" class="chip" text-anchor="middle">{escape(emotion_text)}</text>
    {intensity_dots}
  </g>
  <text x="100" y="592" class="meta">{footer_meta}</text>
</svg>"""


def render_card_png(
    dream: Dream,
    occurred_on: date,
    language: str = DEFAULT_LANGUAGE,
    punchline: str | None = None,
) -> bytes:
    """SVG → PNG bytes（1200×630）。"""
    svg = render_card_svg(dream, occurred_on, language, punchline)
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=1200, height=630))


def card_object_key(token: str) -> str:
    """分享卡片对象 key（S3 前缀 share/；本地模式落盘取末段文件名）。"""
    return f"share/{token}.png"


def save_card_png(png_bytes: bytes, token: str) -> str:
    """PNG 落地（dev 本地 share_static_dir，生产 S3/MinIO，见 storage 适配器）。"""
    return save_object(png_bytes, card_object_key(token), "image/png")


def share_url_for(token: str) -> str:
    """公开落地页链接（只含 token，不含 dream_id）。"""
    return f"{settings.app_base_url}/s/{token}"


def image_url_for(token: str, version: int | None = None) -> str:
    """卡片图公开 URL：S3 模式为 CDN/桶地址，本地为 /static/share。

    version（渲染时间戳秒）作查询参数规避浏览器/CDN 缓存脏图；为 None 时不加。
    """
    url = public_url_for(card_object_key(token))
    return f"{url}?v={version}" if version else url
