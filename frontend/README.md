# Dream Diary Frontend

React 18 + TypeScript + Vite + Tailwind CSS 前端。当前交付范围为里程碑 1–10 全量：落地页、注册（3 步向导含年龄门槛与同意项）、登录、邮箱验证、Dashboard（含情绪热力图、分享入口、梦境全文详情弹窗）、记录向导（文本 / 语音，兼作梦境编辑：`?edit=<dreamId>` 预填已有梦境后保存修改）、梦境解读与追问（梦境编辑后显示过时提示、可手动重新生成）、社区广场（详情模态含完整脱敏正文）。支持双主题切换（暖金 / 冷紫），视觉风格通过 CSS 自定义属性 + `data-theme` 实时切换，无需刷新页面。另提供三个公开页面（`/terms`、`/privacy`、`/how-it-works`，中英日三语，正文数据分别在 `src/content/legal/` 与 `src/content/seo/`），注册同意项、落地页与页脚均链接至此；`/how-it-works` 专门讲「记录越久，越懂你」的语义记忆机制，承载 SEO 长文与 FAQ 结构化数据。

## 环境要求

- Node.js 20 / 22 LTS
- 后端已运行于 `http://127.0.0.1:8000`（Vite dev server 自动代理 `/api` 与 `/verify-email`）

## 安装与运行

```powershell
npm install
npm run dev      # http://localhost:5173
```

## 构建验证

```powershell
npm run build    # tsc --noEmit && vite build
```

## 生产部署

构建产物 `frontend/dist` 直接由**宿主机 Nginx** 托管（裸机部署约定：代码根 `/opt/projects/dream-diary`，站点示例见 [deploy/nginx/dream-diary.conf](../deploy/nginx/dream-diary.conf)，`root` 指向 `/opt/projects/dream-diary/frontend/dist`）。

```bash
cd /opt/projects/dream-diary/frontend
npm ci && npm run build
# 服务器无 Node 时，可在本地构建后把 dist/ 上传到 /opt/projects/dream-diary/frontend/dist
```

- SPA 深链接（`/dreams`、`/login` 等）刷新由 Nginx 的 `try_files $uri $uri/ /index.html` 回退到 `index.html`；`/api`、`/admin`、`/s` 等后端前缀仍反代到后端（`127.0.0.1:8001`）。
- 独立机器用 Docker Compose 全容器方式时，前端由 `web` 服务（Caddy）托管，不适用本节。

## 路由

| 路径 | 页面 |
| --- | --- |
| `/` | 落地页 |
| `/register` · `/login` · `/verify-email` | 注册 / 登录 / 邮箱验证 |
| `/terms` · `/privacy` | 用户服务协议 / 隐私政策（公开，无需登录，中英日三语） |
| `/how-it-works` | 语义记忆机制介绍页（公开，无需登录，中英日三语，含 FAQPage 结构化数据） |
| `/app` | Dashboard（受保护） |
| `/app/record` | 记录向导，`?entry=manual\|voice` 决定入口，`?edit=<dreamId>` 进入编辑模式（受保护） |
| `/app/dreams/:dreamId/analysis` | 梦境解读与追问（受保护） |
| `/app/community` | 社区广场（受保护） |

未匹配路径重定向回首页。分享落地页 `/s/{token}` 由后端渲染，不在前端路由内。

## 技术栈要点

- TanStack Query 5：服务端状态；Zustand 5（persist）：认证态
- 401 单飞自动刷新并重放原请求：`src/lib/api.ts` 内置 token 刷新 SDK；`ensureFreshSession()` 供关键流程（记录页挂载时）按 JWT exp 提前续期，避免表单填完才在保存时撞 401
- 批量埋点 SDK：`src/lib/tracking.ts`（5s / 10 条阈值 + `sendBeacon` 兜底）
- react-i18next：`en` / `zh` / `ja` 三语（`src/i18n/*.json`）；默认 en-US 用裸路径，中文/日文可用 `?lang=zh-CN`、`?lang=ja-JP` 语言直达（供爬虫抓取，不写入 localStorage，不覆盖站内语言偏好）
- SEO 基础层：`src/lib/seo.ts` 的 `SeoManager` 按路由与语言重写 title / description / canonical / hreflang / OG / Twitter / robots；SPA 内仅公开品牌页（`/`、`/how-it-works`、`/terms`、`/privacy`）可收录，其余路由（含 `/app/*`）一律 `noindex, nofollow`；分享落地页 `/s/{token}` 由后端渲染、不经本模块，已开放收录。静态 `public/robots.txt` 与 `public/sitemap.xml`（含三语 hreflang）随构建进 `dist`，由 Nginx 直接命中；`index.html` 内置站点级 `WebApplication` JSON-LD 与 `<noscript>` 兜底文案
- 页面级结构化数据：`applyJsonLd()` 写入单例 `#page-jsonld`，由页面自行设置与清理（如 `/how-it-works` 的 FAQPage），与 `index.html` 的静态 `#site-jsonld` 并存
- PWA：`public/manifest.webmanifest` + `public/sw.js` 构成可安装底座，`src/main.tsx` 仅在构建产物注册 SW（dev 不注册，避免 HMR 缓存干扰）。安装引导见 `src/lib/installPrompt.ts` + `src/components/InstallPrompt.tsx`：Chromium 系监听 `beforeinstallprompt`，点「安装应用」唤起原生安装弹窗；iOS Safari（不派发该事件）给出「分享 → 添加到主屏幕」指引；鸿蒙 / 华为浏览器（ArkWeb 内核会派发 `beforeinstallprompt`，但 `prompt()` 唤不起安装弹窗，点击无反应）归入手动指引，按 UA 中的 `OpenHarmony` / `HarmonyOS` / `HuaweiBrowser` 识别，不显示安装按钮、改为浏览器菜单「添加到桌面」指引，同时不拦截其默认事件以保留浏览器自带入口，`prompt()` 抛错时亦降级为菜单指引；已安装（standalone 显示模式）或用户关闭后 7 天静默期内不再提示
- 线上新版本提醒：每次构建生成指纹 `__BUILD_ID__`（`vite.config.ts` define 注入）并写入 `dist/version.json`；已打开的页面由 `src/lib/appUpdate.ts` 定时（5 分钟）与回到前台时拉取比对，发现新部署即在底部浮出「发现新版本 / 立即更新」提示条（`src/components/UpdateBanner.tsx`，点击整页刷新）。`/version.json` 在 SW 直连清单中，探测失败（旧版产物无此文件 / 离线）静默
- 样式统一走 Tailwind，设计令牌通过 CSS 自定义属性（`--color-primary-*` 等）引用，`tailwind.config.js` 以 `rgb(var(--color-*) / <alpha-value>)` 衔接，`[data-theme]` 属性控制主题切换；新增主题在 `src/index.css` 追加 `[data-theme="xxx"]` 块即可
