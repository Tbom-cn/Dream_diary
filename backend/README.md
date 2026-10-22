# Dream Diary Backend

FastAPI + SQLAlchemy 2.0 (async) 后端。当前交付范围为里程碑 1–10 全量：基础设施与埋点、认证与年龄门槛、梦境记录（文本 / 语音 ASR / 编辑）、安全护栏、AI 解读与追问（含内容编辑后的重解读过时标记）、社区、情绪热力图与分享卡片、推送设备令牌、管理后台、PWA 部署产物。

## 环境要求

- Python **3.13**（开发环境为 conda env `dream_diary`；服务器系统 Python 是 3.12，部署用 `uv venv --python 3.13`）
- 依赖安装（在 `backend/` 目录下）：

```powershell
# 依赖清单以 requirements.txt 为准（pyproject.toml 只承载 ruff / pytest 配置，无 dependencies）
pip install -r requirements.txt
```

## 配置

```powershell
Copy-Item .env.example .env
# dev 环境默认 EMAIL_AUTO_VERIFY=true（注册即返回 token 对，跳过邮箱验证）
```

## 运行

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

- 健康检查：`GET http://127.0.0.1:8000/api/v1/health`
- API 文档：`http://127.0.0.1:8000/docs`
- 管理后台：`http://127.0.0.1:8000/admin`（密码取 `ADMIN_PASSWORD`）

## 数据库重建（删除数据库后如何恢复）

开发期数据库是 SQLite 文件 `backend/dream_diary.db`。**程序启动时不会建表**——表结构由 Alembic 迁移负责（`app/main.py` 的 lifespan 只补种子数据），所以删库后必须手动跑迁移重建，否则会报 `no such table: ...`。

> 注意：`DATABASE_URL=sqlite+aiosqlite:///./dream_diary.db` 是相对路径，**所有命令必须在 `backend/` 目录下执行**，否则会连到别处的库。

```powershell
# 1. 先停掉后端服务（uvicorn），避免文件被占用导致删除/重建失败

# 2. 删除残留文件（连同 WAL / SHM，只删主文件会留下脏状态）
Remove-Item -Force -ErrorAction SilentlyContinue dream_diary.db, dream_diary.db-shm, dream_diary.db-wal

# 3. 用迁移重建全部表（0001 → 0022）
& "C:\Users\doudou\anaconda3\envs\dream_diary\python.exe" -m alembic upgrade head

# 4. 确认版本已到 head（应输出 0022 (head)）
& "C:\Users\doudou\anaconda3\envs\dream_diary\python.exe" -m alembic current

# 5. 启动服务：lifespan 会自动补齐预置标签、危机转介资源等种子数据
& "C:\Users\doudou\anaconda3\envs\dream_diary\python.exe" -m uvicorn app.main:app --reload --port 8000
```

说明：

- 重建只恢复**表结构**，原有数据不可恢复；重建后是空库。
- 若不想用迁移，也可按 ORM 模型直接建表（模型是唯一事实来源）：`await conn.run_sync(Base.metadata.create_all)`，再执行 `alembic stamp head` 标记版本，避免后续 `upgrade` 重复建表。常规情况下**推荐走 `alembic upgrade head`**。
- 若 `upgrade` 中途报错，说明迁移链路有问题，先排查再重试；不要用半成品库启动服务。

## 测试与静态检查

日常开发只跑与改动相关的用例，提交 / 发布前跑全量：

```powershell
python -m pytest -k 关键词     # 只跑相关用例
python -m pytest              # 全量 436 个用例（约 2 分钟）
python -m pytest --lf         # 只重跑上次失败
python -m ruff check .        # 静态检查
python -m evals.run_eval      # AI 内容安全红线评测（CI 同样执行）
```

## 关键说明

- 数据库：开发期 SQLite（`sqlite+aiosqlite`），部署期切换 `DATABASE_URL` 为 PostgreSQL + asyncpg
- 后台任务：`TASK_REGISTRY`（`app/tasks/runner.py`）+ `run_in_background`。`REDIS_URL` 留空时用进程内 FastAPI `BackgroundTasks`（开发默认）；非空时走 ARQ + Redis，需另起 worker 进程：

```powershell
python -m arq app.tasks.worker.WorkerSettings
```

  任务函数签名约定（ARQ 官方风格）：**首参必须为 `ctx: dict`**——ARQ worker 执行任务时会自动注入该上下文；进程内执行时由 `runner._run_swallow` 传 `{}`。漏写 ctx 会导致生产 worker 全部任务 `TypeError: got multiple values for argument`（dev 进程内路径却不报错，测试难以发现）。新增任务模块时，`app/main.py` 与 `app/tasks/worker.py` 都要显式导入。

- LLM 分级超时：单次调用超时默认 `LLM_TIMEOUT_SECONDS`（20s）；解读任务因完整 JSON 大 payload 非流式生成更慢，单独放宽为 `LLM_TIMEOUT_INTERPRETATION_SECONDS`（120s），由 `_generate` 经 `call_llm(timeout=...)` 传入，其余任务（安全分类 / 追问 / 标签）沿用全局超时。生产 ARQ 的 `job_timeout`（1500s）按最坏链路核算（安全分类全超时降级 + 解读最多 2 轮 × 4 次尝试 × 解读超时），调大任一超时需同步复查 `app/tasks/worker.py` 的 `job_timeout`
- 分享卡片：`app/services/share.py` 生成 SVG（依赖宿主机字体，仓库不内置）后由 resvg 渲染 PNG；文案（暴击句）与卡片图均按素材指纹缓存——素材/暴击句不变即复用已渲染的 PNG，跳过 resvg 转码，变化才重渲染。卡片内容语言（teaser / 情绪名 / 暴击句）由 `POST /api/v1/dreams/{id}/share?language=` 决定，前端随当前界面语言下发，缺省回退「梦境当前 ready 解读语言 → 作者账号语言 → en-US」；语言变化会更新卡片语言快照并触发重算重渲染，保证「英文界面分享出英文卡片」。固定文案（品牌名 `🌙 Dream Diary`）恒为英文，不随语言本地化；页脚域名取自 `FRONTEND_BASE_URL` 的 host（未配置则只显示日期）
- 邮件：`SMTP_HOST` 留空为 Mock 模式（验证链接输出到日志），配置后经 `smtplib` 真实发送。新用户注册（`pending` 分支）只发验证邮件，验证链接点击通过后补发欢迎邮件；`auto-verify` 模式注册即完成则注册时发欢迎邮件。发送失败区分处理：永久失败（如 5xx）仅记日志不抛出；瞬时失败（4xx 响应 / 连接类故障，如「454 too frequently sending」）抛 `TransientEmailError`，由 ARQ 按 `TASK_MAX_RETRIES` / `TASK_RETRY_DELAY_SECONDS` 自动重试
- 埋点：服务端权威（注册成功自动写 `age_gate_pass` + `signup_complete`；梦境编辑保存成功自动写 `dream_edit`，带 `content_changed` / `tags_changed`），`POST /api/v1/events/batch` 支持 1 秒 sha256 去重
- 社区卡片脱敏分层：信息流列表只下发 `summary_blurred`（保存时 `build_summary` → `redact_pii` → 截断 160 字符）；卡片详情（`GET /community/cards/{id}`）额外下发 `content_blurred`（`build_blurred_content`：PII 掩码、不截断，正文与片段并存时先正文后片段拼接，正文为空回退片段拼接），供详情页完整阅读原文，卡片轻量与隐私原则不变
- 推送设备令牌：`POST /api/v1/devices/push-token` 按 `token` 全局唯一落库（唯一索引），同一 token 再次注册会刷新平台 / 设备信息并**改判归属当前用户**（设备换账号场景）；`DELETE /api/v1/devices/push-token?token=` 仅注销本人名下的令牌，删除他人令牌时静默不报错。表 `device_push_tokens` 由迁移 `0022` 建立
- 配置：全部由 `app/core/config.py` 从 `.env` / 环境变量读取，字段全集见 [.env.example](./.env.example)。注意 `APP_ENV` 仅是管理后台展示字段，不改变运行时行为
- 进程守护：生产用 systemd / Docker 的 `restart` 策略，**不使用 screen / nohup**
- 管理后台（`app/admin/`）：纯 SSR 表单 + 303 重定向，独立于用户端 JWT（`ADMIN_PASSWORD` + itsdangerous 签名 cookie）。用户管理支持封禁 / 解封 / 物理删除（删除复用注销冷静期口径，连带清除全部个人数据，邮箱可重注册）；「配置中心」只读展示 `backend/.env` 全部条目（敏感值掩码）；「AI 配置」页可将 LLM 网关 / ASR / RAG 参数与功能开关写回 `.env` 并热更新内存（`ASR_ENABLED` / `RAG_ENABLED` / `SHARE_PUNCHLINE_ENABLED` 可即时开关口述转写、记忆检索、暴击句；梦境解读为核心能力始终启用）

## 生产部署（裸机：uv venv + systemd + 宿主机 Nginx）

多项目共存的服务器推荐本方式（约定见仓库根的「硅谷服务器 · 新项目部署指南.md」）：代码根 `/opt/projects/dream-diary`，后端常驻、只监听 `127.0.0.1:8001`，前端 dist 与 TLS 交给宿主机 Nginx。独立机器可用 `deploy/docker-compose.yml` 全容器方式（见根 README）。

```bash
# 0. 服务器级共享基础设施（一次部署，多项目复用）：PostgreSQL + Redis，只绑 127.0.0.1
cd /opt/projects/dream-diary/deploy && POSTGRES_PASSWORD='强随机密码' docker compose -f infra-compose.yml up -d
# 为本项目建库（共享 Postgres 实例，每项目一个 database）
docker exec -it infra-postgres psql -U dream -c "CREATE DATABASE dream_diary;"

# 1. 用 uv 建独立虚拟环境并装依赖（uv 会按需下载 3.13；依赖清单以 requirements.txt 为准）
cd /opt/projects/dream-diary
uv venv --python 3.13
uv pip install -r backend/requirements.txt

# 2. 分享卡片依赖宿主机字体（仓库不内置），缺失会导致中文渲染为空白
sudo apt install -y fonts-noto-cjk fonts-noto-color-emoji

# 3. 运行账户与环境变量：环境变量放 backend/.env（后端应用与 systemd EnvironmentFile 读同一份）
sudo useradd --system --create-home --shell /usr/sbin/nologin dream
sudo chown -R dream:dream /opt/projects/dream-diary
sudo cp deploy/bare-metal.env.example /opt/projects/dream-diary/backend/.env
sudo chown dream:dream /opt/projects/dream-diary/backend/.env && sudo chmod 600 /opt/projects/dream-diary/backend/.env

# 4. 安装 systemd 服务（api 先跑 alembic upgrade head 再起服务；worker 消费 Redis 队列）
sudo cp deploy/systemd/*.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now dream-diary-api dream-diary-worker
```

要点：

- **数据库**：生产必须 PostgreSQL + asyncpg（`DATABASE_URL`），为共享实例中的一个独立 database；开发期 SQLite 仅本地用。
- **任务队列**：生产 `REDIS_URL` 必须非空，ARQ worker 由 `dream-diary-worker.service` 常驻（`python -m arq app.tasks.worker.WorkerSettings`）；ARQ 默认队列名固定，本项目用**专属 Redis 库号**（示例 `/1`）与同机其它项目隔离，否则会互相抢任务。留空则退回进程内 `BackgroundTasks`，重启即丢任务。
- **迁移**：由 `dream-diary-api.service` 的 `ExecStartPre` 自动执行 `alembic upgrade head`，等价容器镜像 CMD；无需手动跑。
- **端口与监听**：只监�