"""异步数据库会话。

开发期：SQLite + aiosqlite；部署期切换 PostgreSQL 仅需改 DATABASE_URL（postgresql+asyncpg://...），
本模块代码无需变动（文档「四、2」主库选型）。
"""

from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

_IS_SQLITE = settings.database_url.startswith("sqlite")

engine = create_async_engine(
    settings.database_url,
    echo=False,
    connect_args={"timeout": 30} if _IS_SQLITE else {},
)

if _IS_SQLITE:
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_pragmas(dbapi_connection, _record):
        """SQLite 开发库：WAL + 忙等待，读写不再互斥，写冲突排队而非立即报错。

        否则默认回滚日志下读写互锁，后台任务持有写锁期间请求端写入会抛
        sqlite3.OperationalError: database is locked。
        """
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession]:
    """FastAPI 依赖：请求级会话，请求结束自动关闭。"""
    async with AsyncSessionLocal() as session:
        yield session
