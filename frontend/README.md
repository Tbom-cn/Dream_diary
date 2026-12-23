# 梦境日记 Web 前端

前端使用 React 18、TypeScript、Vite 和 Tailwind CSS，支持中、英、日三种语言及双主题切换。

## 本地启动

使用 Node.js 22。[启动后端](../backend/README.md)后，在 `frontend/` 目录执行以下命令。

```bash
npm ci
npm run dev
```

打开 [http://localhost:5173](http://localhost:5173)。[Vite](./vite.config.ts) 将 `/api` 和 `/verify-email` 请求转发到 `http://localhost:8000`。

运行 `npm run build` 可检查 TypeScript 类型并构建前端。

## 页面与路由

| 路径 | 页面 |
| --- | --- |
| `/`、`/how-it-works` | 首页、AI 如何参考历史梦境 |
| `/register`、`/login`、`/verify-email` | 注册、登录、邮箱验证 |
| `/terms`、`/privacy` | 服务协议、隐私政策 |
| `/app` | 工作台、情绪热力图和梦境详情 |
| `/app/record` | 新建梦境，追加 `?edit=<dreamId>` 可编辑已有记录 |
| `/app/dreams/:dreamId/analysis` | AI 解读与追问 |
| `/app/community` | 社区广场 |

`/app` 及其子页面需要登录。路由定义见 [src/App.tsx](./src/App.tsx)，翻译文件见 [src/i18n/](./src/i18n/)。
