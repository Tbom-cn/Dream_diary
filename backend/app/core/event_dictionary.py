"""埋点事件字典 allowlist（唯一依据：开发文档 v3.2.1「五、4 埋点事件字典」）。

事件字典是接口契约：服务端写库与客户端埋点必须使用同名事件与同名字段。
/events/batch 端点只接受本字典内的事件名，其余一律计入 rejected。
"""

EVENT_MVP = "MVP"
EVENT_P2 = "P2"

EVENT_DICTIONARY: dict[str, dict[str, object]] = {
    # —— 注册与年龄门槛（里程碑 3，服务端主动写入）——
    "age_gate_pass": {
        "phase": EVENT_MVP,
        "trigger": "完成年龄门槛校验（注册成功时由服务端写入）",
        "props": ["birth_year", "country", "method"],
    },
    "signup_complete": {
        "phase": EVENT_MVP,
        "trigger": "注册成功（服务端写入）",
        "props": ["source", "referrer_share_token"],
    },
    # —— 记录链路（里程碑 4 预留）——
    "record_start": {
        "phase": EVENT_MVP,
        "trigger": "进入记录流程（记录入口已合并，默认展示引导性问题）",
        "props": ["entry"],
    },
    "record_submit": {
        "phase": EVENT_MVP,
        "trigger": "记录提交成功（服务端写业务表同时落事件）",
        "props": ["dream_id", "emotion_primary", "emotion_intensity", "has_voice", "source", "duration_ms"],
    },
    "dream_edit": {
        "phase": EVENT_MVP,
        "trigger": "梦境编辑保存成功（PATCH /dreams/{id}，服务端写入）",
        "props": ["dream_id", "content_changed", "tags_changed"],
    },
    # —— 解读链路（里程碑 5/6 预留）——
    "analysis_request": {
        "phase": EVENT_MVP,
        "trigger": "发起解读",
        "props": ["dream_id", "lens_set"],
    },
    "analysis_view": {
        "phase": EVENT_MVP,
        "trigger": "解读内容展示完成",
        "props": ["dream_id", "schema_version", "first_token_ms"],
    },
    "analysis_reply": {
        "phase": EVENT_MVP,
        "trigger": "用户在解读页继续追问",
        "props": ["dream_id", "round"],
    },
    "analysis_feedback": {
        "phase": EVENT_MVP,
        "trigger": "提交有帮助/没帮助反馈",
        "props": ["dream_id", "helpful", "reason_code"],
    },
    "analysis_regenerate": {
        "phase": EVENT_MVP,
        "trigger": "点击重新生成",
        "props": ["dream_id", "retry_index"],
    },
    # —— 安全转介（监控专用；指标口径以 safety_events 表为准）——
    "safety_referral_shown": {
        "phase": EVENT_MVP,
        "trigger": "高风险转介提示展示（仅实时监控告警用）",
        "props": ["dream_id", "flag_type"],
    },
    "safety_referral_ack": {
        "phase": EVENT_MVP,
        "trigger": "用户确认转介提示（仅实时监控告警用）",
        "props": ["dream_id", "flag_type"],
    },
    # —— 分享（里程碑 8 预留）——
    "share_card_create": {
        "phase": EVENT_MVP,
        "trigger": "生成 #DreamDiary 分享卡片",
        "props": ["dream_id", "channel"],
    },
    "share_link_open": {
        "phase": EVENT_MVP,
        "trigger": "分享链接被打开（打开次数唯一统计口径）",
        "props": ["share_token", "is_new_visitor"],
    },
    # —— 社区（里程碑 7 预留）——
    "community_view": {
        "phase": EVENT_MVP,
        "trigger": "进入社区信息流",
        "props": ["tab", "page"],
    },
    "community_card_view": {
        "phase": EVENT_MVP,
        "trigger": "卡片曝光（≥50% 可见 1s）",
        "props": ["dream_id", "position"],
    },
    "community_like": {
        "phase": EVENT_MVP,
        "trigger": "点赞社区卡片",
        "props": ["dream_id", "owner_is_self"],
    },
    "community_favorite": {
        "phase": EVENT_MVP,
        "trigger": "收藏社区卡片",
        "props": ["dream_id", "owner_is_self"],
    },
    "community_comment": {
        "phase": EVENT_MVP,
        "trigger": "发表评论",
        "props": ["dream_id", "length"],
    },
    "community_report": {
        "phase": EVENT_MVP,
        "trigger": "提交举报（举报同时落 community_reports 表）",
        "props": ["dream_id", "reason_code", "target_type"],
    },
    "community_visibility_toggle": {
        "phase": EVENT_MVP,
        "trigger": "单条或全局切换公开状态",
        "props": ["scope", "to"],
    },
    # —— 数据控制（观测项）——
    "data_export": {
        "phase": EVENT_MVP,
        "trigger": "导出数据",
        "props": ["scope"],
    },
    "data_delete": {
        "phase": EVENT_MVP,
        "trigger": "删除数据",
        "props": ["scope"],
    },
    # —— 订阅（P2 占位）——
    "subscription_start": {
        "phase": EVENT_P2,
        "trigger": "订阅成功（P2 阶段启用）",
        "props": ["plan", "price"],
    },
}

# allowlist：事件名全集
ALLOWED_EVENTS: frozenset[str] = frozenset(EVENT_DICTIONARY)
