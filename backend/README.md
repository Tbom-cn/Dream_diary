# 梦境日记后端

后端使用 FastAPI 和异步 SQLAlchemy，提供账号认证、梦境记录与解读、社区互动、分享卡片和设备推送令牌管理等功能。

## 本地启动

以下命令均在 `backend/` 目录执行。首次使用时，将 [.env.example](./.env.example) 复制为 `.env`，已有配置请保留。

```bash
conda create -n dream_diary python=3.13  # 已有该环境时跳过
conda activate dream_diary
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --port 8000
```

启动后可访问 [API 文档](http://127.0.0.1:8000/docs)和[管理后台](http://127.0.0.1:8000/admin)。后台密码由 `ADMIN_PASSWORD` 设置。

## 开发配置

默认数据库为当前目录下的 `dream_diary.db`。迁移文件更新后，请重新运行 `python -m alembic upgrade head`。用 `python -m alembic current` 可核对版本，当前为 `0022 (head)`。

- 注册默认跳过邮箱验证。要测试验证流程，将 `EMAIL_AUTO_VERIFY` 设为 `false`，并将 `SMTP_HOST` 留空，即可在日志中查看验证链接。
- `LLM_PROVIDER` 和 `ASR_PROVIDER` 分别控制 AI 解读和语音转写，默认均为 `mock`。
- `REDIS_URL` 留空时，FastAPI 在进程内执行后台任务。

## 测试与检查

| 命令 | 用途 |
| --- | --- |
| `python -m pytest` | 运行全部 436 个测试 |
| `python -m ruff check .` | 静态检查 |
| `python -m evals.run_eval` | 评测 AI 内容与安全规则 |
