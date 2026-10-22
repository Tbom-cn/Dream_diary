"""内容语言（content language）契约：与前端 UI 语言（i18n）解耦。

AI 解读/追问输出是模型生成的自由文本，i18n 的 key 翻译覆盖不到，因此内容语言
需要作为一等参数贯穿 prompt、校验器与服务端固定模板：

- 来源：请求参数（query `language`）→ 缺失时回退 users.language → 再回退 DEFAULT_LANGUAGE；
- 落库：dream_analyses.language 记录「生成时语言快照」，异步任务据此构造 prompt，
  避免用户之后切换语言导致历史解读语义错位；
- 归一化：所有外部输入先过 normalize_language，避免 zh / zh-Hans-CN 等变体写库。
"""

DEFAULT_LANGUAGE = "en-US"
SUPPORTED_LANGUAGES: tuple[str, ...] = ("en-US", "zh-CN", "ja-JP")

# 面向 LLM 的语言名称（prompt 指令用）；枚举机器值（lens_id / track / weight 等）
# 不受影响，始终是英文 token。
LANGUAGE_NAMES: dict[str, str] = {
    "en-US": "English (en-US)",
    "zh-CN": "Simplified Chinese (简体中文)",
    "ja-JP": "Japanese (日本語)",
}

_PREFIX_TO_LANGUAGE = {
    "en": "en-US",
    "zh": "zh-CN",
    "ja": "ja-JP",
}


def normalize_language(raw: str | None) -> str:
    """把任意语言标识归一化为受支持的 BCP-47 值；未知 / 空值回退 DEFAULT_LANGUAGE。

    容错 "zh"、"zh-Hans"、"zh-CN"、"ZH_cn" 等变体（大小写与分隔符均归一）。
    """
    if not raw:
        return DEFAULT_LANGUAGE
    normalized = raw.strip().replace("_", "-").lower()
    if not normalized:
        return DEFAULT_LANGUAGE
    prefix = normalized.split("-", 1)[0]
    return _PREFIX_TO_LANGUAGE.get(prefix, DEFAULT_LANGUAGE)


def language_name(language: str) -> str:
    """prompt 指令中引用的语言名称；未登记的语言回退默认语言名称。"""
    return LANGUAGE_NAMES.get(language, LANGUAGE_NAMES[DEFAULT_LANGUAGE])
