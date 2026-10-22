"""健康检查端点（里程碑 1 验收项）。"""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)) -> dict:
    """探活：执行 SELECT 1 确认数据库连接可用。"""
    await db.execute(text("SELECT 1"))
    return {"status": "ok"}
