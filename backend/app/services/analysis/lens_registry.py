"""视角注册表（文档「四、10」，lens_id 取值唯一权威依据）。

- 未登记的 lens_id 一律拒绝渲染（后置校验器据此过滤，LLM 不可自创视角）；
- track 四分区：psychology / neuroscience / symbolic / metaphysical，前端按 track 分区渲染；
- symbolic 轨（symbolic_zhougong / astrology）：默认开启、用户可关闭，条目必须带
  sources 与诠释局限标注；
- metaphysical 轨（metaphysical_wuxing / metaphysical_bagua）：默认开启、用户可关闭，
  条目必须带 sources 与诠释局限标注，confidence 可为 high；
- neuroscience 轨：用户可选（MVP 默认关闭，用户偏好存储属后续里程碑）；
- safety.flag != none 时，所有 track=symbolic 和 track=metaphysical 的视角一律丢弃（validator 执行）。
"""

from dataclasses import dataclass

LensTrack = str  # "psychology" | "neuroscience" | "symbolic" | "metaphysical"


@dataclass(frozen=True)
class LensSpec:
    """单个视角的注册表条目。"""

    lens_id: str
    track: LensTrack
    label: str  # 展示标签（en-US，与「四、10」一致）
    default_enabled: bool
    user_toggleable: bool


_LENS_SPECS: tuple[LensSpec, ...] = (
    LensSpec("psychodynamic", "psychology", "Psychodynamic lens", True, False),
    LensSpec("jungian", "psychology", "Jungian lens", True, False),
    LensSpec(
        "cognitive_experiential", "psychology", "Cognitive-Experiential lens", True, False
    ),
    LensSpec("neuroscience", "neuroscience", "Cognitive Neuroscience lens", False, True),
    LensSpec(
        "symbolic_zhougong", "symbolic", "Traditional Symbolism lens", True, True
    ),
    LensSpec("astrology", "symbolic", "Astrological Symbolism lens", True, True),
    LensSpec(
        "metaphysical_wuxing", "metaphysical", "Wu Xing (Five Elements) lens", True, True
    ),
    LensSpec(
        "metaphysical_bagua", "metaphysical", "Ba Gua (Eight Trigrams) lens", True, True
    ),
)

_LENS_INDEX: dict[str, LensSpec] = {s.lens_id: s for s in _LENS_SPECS}


def get_lens(lens_id: str) -> LensSpec | None:
    """按 lens_id 查注册表；未登记返回 None（调用方拒绝渲染）。"""
    return _LENS_INDEX.get(lens_id)


def is_registered(lens_id: str) -> bool:
    return lens_id in _LENS_INDEX


def default_lens_ids() -> tuple[str, ...]:
    """默认启用集合：心理学三视角 + 象征命理两视角（neuroscience 默认关）。"""
    return tuple(s.lens_id for s in _LENS_SPECS if s.default_enabled)


def psychology_only_ids() -> tuple[str, ...]:
    """L1 困扰模式：仅心理学轨道（回避命理轨道，文档「四、5」）。"""
    return tuple(s.lens_id for s in _LENS_SPECS if s.track == "psychology")
