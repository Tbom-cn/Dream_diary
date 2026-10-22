"""危机转介资源种子（文档「三、1」referral_resources 表）。

L2 高风险梦境触发安全链路时按国家展示；现内置美国 988、中国 12356、日本 よりそい，
后续国家随运营扩展（管理后台/迁移补数据，均走本模块幂等语义）。
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.referral_resource import ReferralResource

# (country, region_label, name, contact, url)
# 均为 24 小时可用的官方/公共危机援助热线。
PRESET_REFERRALS: list[tuple[str, str, str, str, str]] = [
    (
        "US",
        "United States",
        "988 Suicide & Crisis Lifeline",
        "988",
        "https://988lifeline.org",
    ),
    (
        # 国家卫生健康委统一的全国心理援助热线，2025-05-01 起全国启用，24 小时免费。
        "CN",
        "China",
        "全国心理援助热线 12356",
        "12356",
        "https://www.nhc.gov.cn/",
    ),
    (
        # よりそいホットライン：24 小时、多语言（含中英韩）的公共咨询热线。
        "JP",
        "Japan",
        "よりそいホットライン (Yorisoi Hotline)",
        "0120-279-338",
        "https://www.since2011.net/yorisoi/",
    ),
]


async def ensure_referral_resources(session: AsyncSession) -> None:
    """幂等种子：按 (country, name) 补齐缺失的转介资源（不 commit，由调用方决定）。"""
    # 注意：必须用 session.execute 取多列（Row 元组）。
    # session.scalars(select(A, B)) 只返回首列，会让 (country, name) 判断永真，
    # 从而每次启动重复插入（历史上曾因此堆积大量重复行，见 migration 0018）。
    existing = {
        (row[0], row[1])
        for row in (
            await session.execute(
                select(ReferralResource.country, ReferralResource.name)
            )
        ).all()
    }
    for country, region_label, name, contact, url in PRESET_REFERRALS:
        if (country, name) not in existing:
            session.add(
                ReferralResource(
                    country=country,
                    region_label=region_label,
                    name=name,
                    contact=contact,
                    url=url,
                    is_active=True,
                )
            )
    await session.flush()