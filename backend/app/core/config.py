"""应用配置：统一从环境变量 / .env 读取（12-Factor，密钥严禁硬编码）。

开发期形态：SQLite(aiosqlite) + FastAPI BackgroundTasks；
部署期形态（文档「四、2」）：PostgreSQL + ARQ，仅需替换 DATABASE_URL / 切换任务运行器。
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# LLM 各档默认单价（美元 / 百万 tokens，[输入, 输出]）：small/medium 来自文档
# 「四、7」成本假设，large 预留高档位；可经 LLM_PRICE_PER_M 部分覆盖
_DEFAULT_LLM_PRICES: dict[str, tuple[float, float]] = {
    "small": (0.10, 0.40),
    "medium": (0.50, 1.50),
    "large": (3.00, 15.00),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # 应用环境：dev / staging / prod
    app_env: str = "dev"

    # 数据库连接（开发期默认 SQLite；生产切 PostgreSQL：postgresql+asyncpg://...）
    database_url: str = "sqlite+aiosqlite:///./dream_diary.db"

    # JWT（短时 access + refresh，文档「四、2」认证选型）
    jwt_secret: str = "dev-insecure-secret-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30
    email_verification_token_expire_hours: int = 24

    # dev 默认自动激活：注册即 active，跳过邮箱验证流程（token 仍生成但视为已用）
    email_auto_verify: bool = True

    # CORS 允许来源
    cors_origins: list[str] = ["http://localhost:5173"]

    # 管理后台（里程碑 9）：独立鉴权，与用户端 token 体系完全隔离
    admin_password: str = "dev-admin-password"
    # IP 白名单（文档「十、1」ADMIN_ALLOWED_IPS）：空列表 = 不启用白名单限制
    admin_allowed_ips: list[str] = []
    # 红线告警 Webhook（Slack/飞书机器人等，POST JSON {"text": ...}；空 = 不推送仅页面标红）
    alert_webhook_url: str = ""
    # Sentry 跳转链接（模块 8 运维监控外链；空 = 隐藏入口）
    sentry_url: str = ""

    # 验证邮件链接站点基址
    app_base_url: str = "http://localhost:8000"

    # ---- LLM 网关（文档「四、3」：分级 small/medium/large，dev 默认 mock provider）----
    # provider：mock（开发期）/ openai_compatible（生产，OpenAI 兼容 /chat/completions）
    llm_provider: str = "mock"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    # 单次调用超时（秒，文档「四、3」：20s 超时后重试/降级）
    llm_timeout_seconds: float = 20.0
    # 解读任务（interpretation）专用超时（秒）：完整 JSON 大 payload 非流式
    # 生成耗时更长；其余任务（安全分类/追问/标签等）沿用 llm_timeout_seconds
    llm_timeout_interpretation_seconds: float = 120.0
    # 各分级主模型与降级模型（候选链：[primary, fallback]，每候选重试 1 次）
    llm_model_small: str = "mock-small"
    llm_model_small_fallback: str = "mock-small-fallback"
    llm_model_medium: str = "mock-medium"
    llm_model_medium_fallback: str = "mock-medium-fallback"
    llm_model_large: str = "mock-large"
    llm_model_large_fallback: str = "mock-large-fallback"
    # 月度成本预算（美元），超限告警（文档「四、7」：$200/月）
    llm_monthly_budget_usd: float = 200.0
    # 采样温度：结构化输出（解读/标签/分类）低温；多轮追问聊天高温
    llm_temperature_structured: float = 0.4
    llm_temperature_chat: float = 0.7
    # 用户级限流：每用户每分钟 LLM 请求上限（多轮追问；<=0 = 不启用）
    llm_user_rate_limit_per_minute: int = 12
    # 各档单价（美元/百万 tokens，[输入, 输出]）：换模型时同步在 .env 更新
    llm_price_per_m: dict[str, tuple[float, float]] = dict(_DEFAULT_LLM_PRICES)

    @field_validator("llm_price_per_m", mode="before")
    @classmethod
    def _fill_price_defaults(cls, v):
        """允许 .env 只覆盖部分档位，未提供的档位沿用默认单价。"""
        if isinstance(v, dict):
            return {**_DEFAULT_LLM_PRICES, **v}
        return v

    # ---- 任务运行器（文档「四、2」：dev 用 BackgroundTasks，生产切 ARQ）----
    # Redis 地址；空 = 无 Redis，回退 BackgroundTasks 进程内执行
    redis_url: str = ""
    # ARQ 任务重试次数与延迟（秒）
    task_max_retries: int = 3
    task_retry_delay_seconds: int = 30

    # ---- 账号注销冷静期 ----
    # 注销后数据保留天数：超过该天数由 purge_expired_deleted_accounts 作业物理
    # 清除，之后邮箱可重新注册；期间账号可恢复、邮箱保持占用（防冒名抢注）。
    account_deletion_grace_days: int = 30

    # ---- 邮件（SMTP，文档「二」验证邮件 / 注册欢迎邮件）----
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    email_from: str = "Dream Diary <noreply@example.com>"
    # 是否发送注册欢迎邮件（依赖 SMTP 配置；SMTP 未配置时自动跳过）
    welcome_email_enabled: bool = True

    # ---- 语音转写 ASR（文档「二」：口述梦境）----
    # 功能开关（管理后台 /admin/ai 可热更新）：关闭后 /api/v1/asr/transcribe 返回 503
    asr_enabled: bool = True
    # provider：mock（固定样例）/ openai_compatible（Whisper 兼容 /audio/transcriptions）
    #           / volcengine（火山引擎豆包录音文件识别极速版 flash）
    asr_provider: str = "mock"
    asr_api_key: str = ""
    asr_base_url: str = "https://api.openai.com/v1"
    asr_model: str = "whisper-1"
    asr_timeout_seconds: float = 60.0
    # 火山引擎极速版（flash）鉴权：新版控制台用 X-Api-Key；
    # 旧版控制台改用 X-Api-App-Key(APP ID) + X-Api-Access-Key(Access Token)。
    asr_volc_api_key: str = ""
    asr_volc_app_key: str = ""
    asr_volc_access_key: str = ""
    # 资源 ID：极速版固定 volc.bigasr.auc_turbo
    asr_volc_resource_id: str = "volc.bigasr.auc_turbo"
    # 语种：留空 = 自动识别；可填 zh-CN / en-US 等
    asr_volc_language: str = ""
    asr_volc_base_url: str = "https://openspeech.bytedance.com"

    # ---- RAG 记忆检索（文档「四、5」：个人语义记忆库）----
    # 功能开关（管理后台 /admin/ai 可热更新）：关闭后解读不注入历史梦境上下文
    rag_enabled: bool = True
    # 嵌入走 OpenAI 兼容 /embeddings；api_key 空 = 跳过嵌入，回退近 30 天标题
    rag_embedding_api_key: str = ""
    rag_embedding_base_url: str = "https://api.openai.com/v1"
    rag_embedding_model: str = "text-embedding-3-small"
    rag_embedding_timeout_seconds: float = 30.0
    rag_top_k: int = 8
    # 混合重排权重：相似度 + 新近度
    rag_recency_weight: float = 0.3

    # ---- 对象存储（文档「四、2」：dev 本地 /static，生产 S3+CDN）----
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_region: str = ""
    # 公网访问基址（CDN/S3 域名，用于拼接分享卡片 URL；空 = 用本地 /static）
    s3_public_base_url: str = ""

    # ---- 解读（里程碑 6）----
    # 免费配额（文档「六、3」）：解读每日 3 条 / 每月 30 条（口径：有 ready 解读的
    # distinct dream 数，按 users.timezone 自然日；重新生成不占新配额）
    analysis_daily_quota: int = 3
    analysis_monthly_quota: int = 30

    # ---- 社区（里程碑 7）----
    # 同一目标的独立举报人数达到该阈值即自动下架（AI 复审命中则不受阈值限制，直接处置）
    community_report_takedown_threshold: int = 3

    # ---- 分享（里程碑 8）----
    # 功能开关（管理后台 /admin/ai 可热更新）：关闭后暴击句不调用 LLM，仅渲染第一行
    share_punchline_enabled: bool = True
    # 分享卡片 PNG 输出目录（dev 落本地并由 /static 托管；生产切 S3+CDN 仅改上传实现）
    share_static_dir: str = "./static/share"
    # 分享落地页 CTA 指向的前端站点
    frontend_base_url: str = "http://localhost:5173"


settings = Settings()
