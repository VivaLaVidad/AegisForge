# ComfyUI 版本化工作流模板（Cloud-Only / Zero Local VRAM）

本目录存放按 Git 确定性归一化管理（[`scripts/normalize_comfy_workflow.py`](../../scripts/normalize_comfy_workflow.py)）的 ComfyUI API JSON 工作流模板，遵循 `Comfy-Org/comfy-mcp` 与 `comfy-cli --where cloud` 路由规范，避免本机 6GB 显存托管重型扩散模型：

- `song_ink_card_art_v1.api.json`：宋代水墨工笔卡画生成工作流（已做键排序、固定 Seed 与元数据脱敏，支持字节级幂等比对）
- `wuxing_ui_icon_v1.api.json`：五行古风 UI 图标生成工作流（配合 `scripts/asset_qa_validator.py` 零 LLM 白边与色域门禁）
- `comfy_mcp_cloud_config.example.json`：官方云端路由配置示例（严格排除非商用 FLUX `[dev]` 本地权重与黑名单高危仓库）
