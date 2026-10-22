# Dream Diary API 镜像（里程碑 10 部署产物；构建 context = backend/）
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 系统字体：分享卡片 SVG→PNG 由 resvg 使用「宿主系统字体」渲染，仓库不内置字体文件。
#  - fonts-noto-cjk：中/日/韩字形（含拉丁字形），缺失时中文文案会渲染成空白；
#  - fonts-noto-color-emoji：卡片 logo 的 🌙 等彩色 emoji。
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-noto-cjk fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

# 先装依赖再拷代码，充分利用层缓存
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# 分享卡片 PNG 目录（compose 以命名卷挂载 /app/static/share 持久化）
ENV SHARE_STATIC_DIR=/app/static/share

EXPOSE 8000

# 启动前先执行数据库迁移（alembic 连接串从 DATABASE_URL 环境变量注入）
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
