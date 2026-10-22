"""DeclarativeBase 与时间工具。

时间存储约定（文档「三、1」通用约束）：所有时间统一以 UTC 存储。
开发期 SQLite 不保留时区信息，统一存 naive UTC，避免 aware/naive 混合比较；
切换 PostgreSQL 后口径不变。
"""

from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase


def utc_now() -> datetime:
    """当前 UTC 时间（naive，供数据库列 default 使用）。"""
    return datetime.now(UTC).replace(tzinfo=None)


def to_naive_utc(dt: datetime) -> datetime:
    """把任意输入时间归一化为 naive UTC。"""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    """全部 ORM 模型的声明基类。"""
