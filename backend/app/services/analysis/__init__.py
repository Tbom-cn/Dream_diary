"""双轨解读服务包（里程碑 6，文档「三、2 / 四、10 / 九」）。

- lens_registry：视角注册表（lens_id 唯一权威依据）；
- schema：LLM 输出 Pydantic Schema 与固定免责声明；
- prompts：解读 prompt 构造与 prompt_version；
- validator：生成后置校验器（禁忌/语言/confidence/safety 裁剪/disclaimer 注入）；
- service：解读后台任务（安全模式路由、配额、版本管理）。
"""
