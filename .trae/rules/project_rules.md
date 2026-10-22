---
description: 梦境日记项目通用的开发环境与结构约定
globs:
alwaysApply: true
---

# 梦境日记 · 项目规则

## 1. 运行环境（务必遵守，避免反复试错）

本项目后端统一使用 conda 虚拟环境 **`dream_diary`**，不要用默认/系统 Python 测试。

- 环境名：`dream_diary`
- 解释器绝对路径（Windows）：`C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe`
- Python 版本：3.13.x

执行后端命令时，二选一：

```powershell
# 方式 A：直接使用绝对路径解释器（推荐，稳定）
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m pytest
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m ruff check .

# 方式 B：激活环境后执行
conda activate dream_diary
python -m pytest
```

注意：本机 conda 版本较老，**没有 `conda run` 子命令**，请勿使用 `conda run -n dream_diary ...`。

所有后端命令的工作目录为 `backend/`（先 `cd backend`，即 RunCommand 的 `cwd` 设为 `d:\MyProjects\dream_diary\backend`）。

## 2. 项目结构（现行版本）

- `backend/` — FastAPI + SQLAlchemy 2.0(async) 后端，配置由 `app/core/config.py` 从环境变量 / `.env` 读取（不要用 config.ini）。
- `frontend/` — React 18 + TypeScript + Vite + Tailwind CSS 前端。
- `deploy/` — 生产部署，两套并存：Docker Compose（`docker-compose.yml` / `Caddyfile` / `*.Dockerfile`）与裸机源码（`bare-metal.env.example` / `systemd/` / `nginx/`）。
- `项目开发文档.md` — 产品与设计意图（历史基线）。**代码是唯一事实来源**，文档与代码不一致时以代码为准，不要逐条同步该文档；较大改动时另建升级/变更文档。

## 3. 常用命令

```powershell
# 后端测试与静态检查（在 backend/ 下）
# 日常开发：只跑与改动相关的用例，避免每次全量（全量 393 用例约 2 分钟）
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m pytest tests/test_dreams_create.py
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m pytest -k 关键词
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m pytest --lf      # 只重跑上次失败
# 提交 / 发布前：跑全量测试 + 静态检查（CI 在 PR 时同样跑全量 + 安全红线评测）
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m pytest
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m ruff check .
& "C:\Users\boyfe\Anaconda3\envs\dream_diary\python.exe" -m uvicorn app.main:app --reload --port 8000

# 前端（在 frontend/ 下）
npm run dev
npm run build
```

## 4. 代码与文档约定

- 代码注释、文档、回复均使用中文。
- 前端样式统一走 Tailwind；断点使用默认 `sm/md/lg/xl`，不新增独立媒体查询 CSS 文件。
- 保持既有设计令牌（`frontend/src/index.css` 与 `tailwind.config.js`）一致，不要随意改主题色。

## 5. README 同步要求（强制）

仓库有三个 README，是使用者了解项目的第一入口，历史上因未随开发同步而丢失过内容。**任何必要的代码修改，必须在同一次改动内更新对应 README**，不要攒到最后或留给下一个人。

各 README 的职责范围：

- 根 `README.md` — 技术栈、主要能力、环境要求、本地启动、目录结构、生产部署（部署方式的增删与命令变化）。
- `backend/README.md` — 交付范围、依赖安装方式、迁移 head 版本、测试数量、后台任务与关键机制说明。
- `frontend/README.md` — 交付范围、路由表、i18n 支持语种、构建与运行方式、技术栈要点。

触发同步的常见改动（示例，非穷举）：

- 新增 / 删除 API 能力、页面或路由 → 更新前端 README 的路由表与交付范围、根 README 的主要能力。
- 新增 Alembic 迁移 → 更新 backend README 的迁移版本号（如 `0001 → 0015`、`0015 (head)`）。
- 依赖或运行方式变化（requirements、启动命令、环境变量、新增外部服务如 Redis）→ 更新对应 README 的安装 / 运行 / 配置说明。
- 部署产物变化（`deploy/` 下新增 Compose / systemd / Nginx / env 模板）→ 更新根 README 的目录结构与生产部署段。
- 测试数量、i18n 语种、CLI 命令等可被一键核实的事实变化 → 同步更新。

原则：

- README 中的数字、文件名、命令必须可被代码核实；无法核实或已过时的内容要么更新要么删除，不保留猜测性描述。
- 完成任务前自查一次：本次改动是否触及上述任一触发条件，若触及则 README 必须一并改完。
- 更新 README 优先编辑既有文件；除非确有需要，不新建文档文件。
