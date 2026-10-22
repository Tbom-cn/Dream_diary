"""预置标签库与幂等种子（文档「六、2」：关键词云分组，en-US）。

48 条预置标签分 3 组：scenario(20) / entity(14) / setting(14)。
原 sensation（感受）组与第一步情绪重复，已移除：情绪词（euphoric/anxious/confused）删除，
失重 / 无法动弹 / 清醒梦 作为梦境情景归入 scenario。
用户提交里出现但不在库中的标签按自定义标签（category="custom"）落库。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tag import Tag

# (category, name)，保持文档定义顺序；匹配与展示均沿用此顺序
PRESET_TAGS: list[tuple[str, str]] = [
    # 情景 scenario (20)
    ("scenario", "falling"),
    ("scenario", "flying"),
    ("scenario", "being chased"),
    ("scenario", "teeth falling out"),
    ("scenario", "being late"),
    ("scenario", "taking an exam"),
    ("scenario", "drowning"),
    ("scenario", "losing something"),
    ("scenario", "meeting a celebrity"),
    ("scenario", "driving"),
    ("scenario", "getting married"),
    ("scenario", "pregnancy"),
    ("scenario", "death of a loved one"),
    ("scenario", "arguing"),
    ("scenario", "hiding"),
    ("scenario", "swimming"),
    ("scenario", "climbing"),
    ("scenario", "weightless"),
    ("scenario", "paralyzed"),
    ("scenario", "lucid"),
    # 事物/人物 entity (14)
    ("entity", "stranger"),
    ("entity", "family member"),
    ("entity", "ex-partner"),
    ("entity", "animal"),
    ("entity", "snake"),
    ("entity", "spider"),
    ("entity", "dog"),
    ("entity", "cat"),
    ("entity", "baby"),
    ("entity", "crowd"),
    ("entity", "friend"),
    ("entity", "doctor"),
    ("entity", "mirror"),
    ("entity", "key"),
    # 环境/地点 setting (14)
    ("setting", "water"),
    ("setting", "ocean"),
    ("setting", "forest"),
    ("setting", "house"),
    ("setting", "school"),
    ("setting", "city"),
    ("setting", "hospital"),
    ("setting", "dark room"),
    ("setting", "sky"),
    ("setting", "bridge"),
    ("setting", "mountain"),
    ("setting", "beach"),
    ("setting", "office"),
    ("setting", "cave"),
]


async def ensure_preset_tags(session: AsyncSession) -> None:
    """幂等种子：按 PRESET_TAGS 顺序补齐缺失的预置标签（不 commit，由调用方决定）。"""
    existing = set(
        (await session.scalars(select(Tag.name).where(Tag.is_preset.is_(True)))).all()
    )
    for category, name in PRESET_TAGS:
        if name not in existing:
            session.add(Tag(name=name, category=category, is_preset=True))
    await session.flush()
