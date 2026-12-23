# 梦境日记（Dream Diary）

梦境日记面向成年用户。你可以用文字或语音记录梦境，阅读 AI 解读并继续追问，还可以通过热力图回顾情绪变化，或将梦境匿名分享到社区。

## 项目结构

| 目录 | 模块 | 技术栈 |
| --- | --- | --- |
| [backend/](./backend/) | API 和管理后台 | FastAPI、SQLAlchemy、Alembic |
| [frontend/](./frontend/) | Web 前端 | React、TypeScript、Vite、Tailwind CSS |
| [apple/](./apple/) | iOS 客户端 | Expo、React Native |

## 本地运行 Web 版

安装 Conda 和 Node.js 22，打开两个终端。后端指南会带你创建 Python 3.13 环境。

1. 在第一个终端按[后端指南](./backend/README.md)安装依赖、初始化数据库并启动 API。打开[健康检查](http://127.0.0.1:8000/api/v1/health)，确认返回 `{"status":"ok"}`。
2. 在第二个终端按[前端指南](./frontend/README.md)安装依赖并启动开发服务。
3. 打开 [http://localhost:5173](http://localhost:5173)，注册账号后即可记录第一条梦境。

示例配置使用 SQLite，AI 解读和语音转写默认返回模拟结果。本地体验无需外部服务密钥。
