# 梦境日记 (Dream Diary)

AI 梦境记录与解读应用：用户口述或书写梦境，由 AI 生成解读、追问与标签，并以匿名方式在社区分享。产品定位成人向（18+），以 **PWA** 形态部署上线。

代码是唯一的事实来源；[项目开发文档.md](./项目开发文档.md) 为**产品与设计意图的历史基线**（已不再逐条同步，仅记录不可从代码还原的设计意图）。

## 技术栈

- **后端** `backend/`：Python 3.13 · FastAPI · SQLAlchemy 2.0 (async) · Alembic · Pydantic v2
  - 开发期数据库 SQLite (aiosqlite)；部署期切 PostgreSQL + asyncpg
  - 后台任务：开发期 FastAPI `BackgroundTasks`；生产期 ARQ + Redis
- **前端** `frontend/`：React 18 · TypeScript · Vite · Tailwind CSS（TanStack Query · Zustand · react-i18next）
- **部署** `deploy/`：两种方式二选一
  - 裸机源码（**多项目共存的服务器推荐**）：uv venv + systemd + 宿主机 Nginx，后端只监听 `127.0.0.1:8001`；PostgreSQL / Redis 为服务器级共享实例，多项目分库 / 分 Redis 库号复用
  - Docker Compose（独立机器）：Caddy + api + worker + PostgreSQL + Redis 全家桶

## 主要能力

- 梦境记录：文本输入 / 语音转写（ASR），支持编辑已有记录（复用记录向导预填后保存，标题 / 正文 / 情绪 / 片段 / 标签等），长文完整查看（工作台 / 热力图下钻 / 社区详情弹窗，不截断）
- AI 解读：多轨道视角解读（心理学 / 象征命理 / 中国传统玄学）+ 多轮追问（LLM 网关，支持 mock / OpenAI 兼容）；解读生成后再编辑梦境会标记「过时」，可手动重新生成（重新生成同样占用解读配额）
- 自动打标签、RAG 个人语义记忆（解读时只在该用户自己的历史梦境中检索，按语义相似度 + 新近度混合重排，命中项标注来源注入解读上下文；这正是「记录越久，越懂你」的实现，介绍页见 `/how-it-works`）
- 公开页面与 SEO：`/`、`/how-it-works`（语义记忆机制长文 + FAQ 结构化数据）、`/terms`、`/privacy` 可被搜索引擎收录（中英日三语，`hreflang` 指向 `?lang=zh-CN` / `?lang=ja-JP`）；分享落地页 `/s/{token}` 是后端渲染的公开传播页，同样开放收录并带 `canonical`；`/app/*` 与邮箱验证页一律 noindex，`robots.txt` 与 `sitemap.xml` 随前端构建产物发布
- 社区：梦境默认匿名公开，可设私有或全局关闭；举报 AI 自动复审；卡片详情含完整脱敏正文（PII 掩码、不截断）
- 分享卡片（LLM 生成「暴击句」+ SVG → PNG，本地 / S3 存储，按素材指纹缓存文案与卡片图）
- 管理后台（看板 / 用户（封禁·解封·删除）/ 内容 / 举报 / 安全事件 / 知识库 / 配置中心 / AI 配置 / 运维）
- PWA（可安装）：提供 `manifest.webmanifest` 与 Service Worker，支持在桌面 / 手机主屏幕以独立应用图标安装启动；未安装时页面底部浮出安装引导（Chromium 系一键唤起原生安装弹窗，iOS Safari 给出「添加到主屏幕」指引，鸿蒙 / 华为浏览器改为浏览器菜单「添加到桌面」指引）；服务器发布新版本后，已打开页面会提示刷新
- 安全护栏（PII 检测、禁忌内容检测、免责声明）、埋点（服务端权威）
- 推送设备令牌：iOS / Android 客户端注册 / 注销设备推送令牌（`POST` / `DELETE /api/v1/devices/push-token`），同一令牌归唯一用户，设备换账号自动改判归属

## 环境要求

- Python **3.13**（开发环境为 conda 虚拟环境 `dream_diary`；服务器系统 Python 是 3.12，部署时用 `uv venv --python 3.13` 让 uv 自动拉取 3.13）
- Node.js **22 LTS**（前端构建；方式一部署时服务器同样需要 Node 22）

## 本地启动

### 1. 后端（`backend/`）

```powershell
cd backend

# 激活项目 conda 环境（环境名 dream_diary）
conda activate dream_diary

# 安装依赖
pip install -r requirements.txt

# 配置环境变量（复制示例后按需修改）
Copy-Item .env.example .env
# dev 默认 EMAIL_AUTO_VERIFY=true，注册直接返回 token，跳过邮箱验证

# 执行数据库迁移
alembic upgrade head

# 启动服务
python -m uvicorn app.main:app --reload --port 8000
```

- 健康检查：`http://127.0.0.1:8000/api/v1/health`
- API 文档：`http://127.0.0.1:8000/docs`
- 管理后台：`http://127.0.0.1:8000/admin`（密码取 `ADMIN_PASSWORD`）

所有后端配置统一由 `app/core/config.py` 从 `.env` / 环境变量读取，字段说明见 [backend/.env.example](./backend/.env.example)。

### 2. 前端（`frontend/`）

```powershell
cd frontend
npm install
npm run dev      # http://localhost:5173（Vite 自动代理 /api 到后端 8000）
```

> 执行 `npm run build` 生成 `frontend/dist` 后，后端会在根路径托管该产物：访问 `http://127.0.0.1:8000/` 即为前端页面，刷新 `/dreams`、`/login` 等深链接由后端回退到 `index.html`（`/api`、`/admin` 等后端前缀仍走后端，未命中返回 404）。

### 3. 测试与静态检查（`backend/`）

```powershell
python -m pytest
python -m ruff check .
```

## 目录结构

```
dream_diary/
├── backend/            # FastAPI 后端
│   ├── app/            # 应用代码（core / db / models / routers / schemas / services / tasks / admin）
│   ├── alembic/        # 数据库迁移
│   ├── evals/          # AI 内容质量评测（golden set + judge）
│   └── tests/          # pytest 测试
├── frontend/           # React + Vite 前端
│   ├── src/            # 组件 / 页面 / 内容（legal、seo 长文） / i18n / stores / lib（含 SEO 元信息管理）
│   └── public/         # PWA 图标、manifest 与 sw.js，robots.txt、sitemap.xml
├── deploy/             # 生产部署
│   ├── infra-compose.yml        # 服务器级共享基础设施：PostgreSQL + Redis（多项目复用）
│   ├── bare-metal.env.example   # 方式一：裸机环境变量模板（复制为 /opt/projects/dream-diary/backend/.env）
│   ├── systemd/                 # 方式一：api / worker 的 systemd unit（uv venv）
│   ├── nginx/                   # 方式一：宿主机 Nginx 站点示例（sites-available）
│   ├── docker-compose.yml       # 方式二：Compose 编排（api / worker / db / redis / web）
│   ├── Caddyfile · *.Dockerfile # 方式二：镜像与反代配置
│   └── .env.example             # 方式二：Compose 环境变量模板
├── .trae/rules/        # Trae 项目规则（开发环境约定）
└── 项目开发文档.md      # 产品与设计意图（历史基线）
```

## 生产部署

两种方式二选一：**多项目共存的服务器用方式一**（本机约定见「硅谷服务器 · 新项目部署指南.md」）；独立机器用方式二。配置项以 [backend/.env.example](./backend/.env.example) 为全量清单。

进程守护一律用 systemd / Docker 的 `restart` 策略，**不使用 screen / nohup**。

### 方式一：裸机源码（uv + systemd + 宿主机 Nginx）

适合「服务器已跑 Nginx、按域名反代多个本地端口」的场景：代码根 `/opt/projects/dream-diary`，后端用 uv 虚拟环境常驻、只监听 `127.0.0.1:8001`，前端 dist 由宿主机 Nginx 托管，HTTPS 证书由 `certbot --nginx` 签发并接管。

```bash
# 0. 服务器级共享基础设施（一次部署，多项目复用）：PostgreSQL + Redis，只绑 127.0.0.1
cd deploy && POSTGRES_PASSWORD='强随机密码' docker compose -f infra-compose.yml up -d
# 为本项目建库（共享 Postgres 实例，每项目一个 database；-d 必须指定，否则会默认连与用户同名的库）
docker exec -it infra-postgres psql -U dream -d postgres -c "CREATE DATABASE dream_diary;"
# Redis 与 Postgres 同一个 compose 起，无需建库、只分库号（本项目示例 /1）；自检实例是否在跑
docker exec infra-redis redis-cli ping   # 返回 PONG 即正常

# 1. 拉代码到 /opt/projects/dream-diary，用 uv 建独立虚拟环境并装依赖（uv 会按需下载 3.13）
cd /opt/projects/dream-diary
uv venv --python 3.13
uv pip install -r backend/requirements.txt

# 2. 字体依赖：分享卡片 SVG→PNG 依赖宿主机字体（仓库不内置），缺失会导致中文渲染为空白
sudo apt install -y fonts-noto-cjk fonts-noto-color-emoji

# 3. 运行账户与环境变量（.env 固定放 backend/.env，后端应用与 systemd 读同一份。systemd 解析：值内不要写行内注释、含空格的值要加引号）
sudo useradd --system --create-home --shell /usr/sbin/nologin dream
# 本地改好一份生产 .env 再上传，比在服务器上编辑方便：以 deploy/bare-metal.env.example 作生产必填清单、
# backend/.env.example 作全量项；注意别用本地开发那份 backend/.env，另存一个生产文件（如 backend/.env.prod，勿提交）
# 然后在**本地**执行（<服务器> 与 <本地生产env文件> 换成实际值）：
#   scp <本地生产env文件> root@<服务器>:/opt/projects/dream-diary/backend/.env
sudo chown -R dream:dream /opt/projects/dream-diary
sudo chmod 600 /opt/projects/dream-diary/backend/.env

# 4. 安装 systemd 服务（api 自动先跑 alembic upgrade head 再起服务；worker 消费 Redis 队列）
sudo cp deploy/systemd/*.service /etc/systemd/system/ && sudo systemctl daemon-reload
sudo systemctl enable --now dream-diary-api dream-diary-worker

# 5. 前端构建产物交给宿主机 Nginx 托管（需 Node 22；服务器无 Node 时可本地构建后上传 dist）
#    NodeSource 安装 Node 22 LTS：
#    curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs
cd /opt/projects/dream-diary/frontend && npm ci && npm run build

# 6. Nginx + HTTPS：certbot 全权接管（自动签发、写 SSL 指令、加 80→443 跳转并 reload）
#    仓库的 dream-diary.conf 只写 HTTP(80) 站点，SSL 指令由 certbot 补入，无需手写证书路径。
sudo apt install -y certbot python3-certbot-nginx
sudo cp deploy/nginx/dream-diary.conf /etc/nginx/sites-available/dream-diary.conf
# 改好文件里的 server_name / root / 后端端口后启用（先起 80，certbot 才能过 http-01 校验）
sudo ln -sf /etc/nginx/sites-available/dream-diary.conf /etc/nginx/sites-enabled/dream-diary.conf
sudo nginx -t && sudo systemctl reload nginx
# 接管：签发证书 + 往该 server 块写入 ssl 指令 + 加 80→443 跳转 + reload
# （首次会要邮箱、同意条款；续期由 certbot.timer 自动完成，证书路径不用管）
sudo certbot --nginx -d dream.colorisland.net
```

**上传 / 保留清单（方式一：服务器上构建）**

后端只传运行期用到的部分（口径与 `backend/.dockerignore` 一致）：

- 传：`app/`、`alembic/` + `alembic.ini`、`requirements.txt`、`evals/`、`pyproject.toml`、`.env`。
- 不传：`tests/`（仅开发 / CI 用）、`static/`（dev 期生成的分享卡片 PNG，生产落 `SHARE_STATIC_DIR`）、`dream_diary.db*`（dev SQLite 库）、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`。
- ⚠️ `evals/` 不能省：管理后台「知识库评测」运行时会 `from evals.run_eval import main`（见 `app/services/knowledge_eval.py`），缺失则该功能不可用。

前端在服务器上构建（`npm ci && npm run build`）：**除 `node_modules/`、`dist/` 外，`frontend/` 其余文件全传**。构建入口与配置同样必需，勿漏：`index.html`（Vite 入口）、`postcss.config.js` + `tailwind.config.js`（Tailwind 处理）、`tsconfig.json`（`build` 脚本先跑 `tsc --noEmit`）、`vite.config.ts`，以及 `src/`、`public/`、`package.json`、`package-lock.json`。

`deploy/` 按方式取舍：方式一需要 `infra-compose.yml`、`bare-metal.env.example`、`systemd/`、`nginx/`（分别用于第 0 / 3 / 4 / 6 步）；方式二专属的 `docker-compose.yml`、`Caddyfile`、`api.Dockerfile`、`web.Dockerfile`、`.env.example` 只在方式二用，纯方式一部署可忽略。

用 `git clone` 会连同 `tests/` 一起拉下来，不影响运行；只想同步必要文件时：

```bash
rsync -av \
  --exclude='__pycache__/' --exclude='.pytest_cache/' --exclude='.ruff_cache/' \
  --exclude='tests/' --exclude='static/' --exclude='*.db*' \
  backend/ /opt/projects/dream-diary/backend/
```

关键约定：

- `deploy/bare-metal.env.example` 里标出的项（`APP_ENV` / `DATABASE_URL` / `JWT_SECRET` / `ADMIN_PASSWORD` / `EMAIL_AUTO_VERIFY` / `CORS_ORIGINS` / `APP_BASE_URL` / `FRONTEND_BASE_URL` / `REDIS_URL` 等）是必须显式覆盖的，默认值是 dev 值。
- PostgreSQL / Redis 为服务器级共享实例（`deploy/infra-compose.yml`）：每项目一个 database、一个 Redis 库号（本项目示例 `/1`）。ARQ 默认队列名固定，共用同一库号会互相抢任务。
- 后端只监听 `127.0.0.1:8001`，由宿主机 Nginx 反代；反代路由集合与 `deploy/Caddyfile` 的 `@backend` 保持一致。
- 服务经 systemd 守护（`Restart=always`、`enable` 开机自启），并设 `MemoryMax` 防单项目拖垮整机；日志用 `journalctl -u dream-diary-api -f` / `-u dream-diary-worker -f`。
- SPA 深链接回退有两层：后端内置回退（`app.main.SPAStaticFiles`，直连 uvicorn 时刷新 `/dreams` 这类路由会回退 `index.html`，`/api`、`/admin` 等后端前缀仍返回原生 404）；裸机部署由 Nginx 直接托管 dist，回退交给 `try_files $uri $uri/ /index.html`。
- 生产任务队列走 ARQ + Redis（`REDIS_URL` 非空即启用），需 `dream-diary-worker` 常驻；`REDIS_URL` 留空则退回进程内 `BackgroundTasks`（仅适合开发）。

### 方式二：Docker Compose（独立机器）

```powershell
cd deploy
Copy-Item .env.example .env   # 填写 DOMAIN / POSTGRES_PASSWORD / JWT_SECRET / ADMIN_PASSWORD
docker compose up -d --build
```

镜像版本化与回滚：修改 `.env` 中的 `IMAGE_TAG` 后 `docker compose pull api worker && docker compose up -d`。CI（`.github/workflows/ci.yml`）在 main 推送且 backend / frontend 两个 job 全绿后，用 `deploy/api.Dockerfile` 构建 API 镜像并推送到 GHCR（tag = commit sha 与 latest）。

> 注意：本方式自带 `web`（Caddy）与 `db` / `redis` 容器，会占用宿主机 80/443 并各起一套数据库。若服务器已有 Nginx、且需多项目共用 DB/Redis，请改用方式一。



sudo systemctl restart dream-diary-api dream-diary-worker
systemctl status dream-diary-worker --no-pager
journalctl -u dream-diary-worker -f