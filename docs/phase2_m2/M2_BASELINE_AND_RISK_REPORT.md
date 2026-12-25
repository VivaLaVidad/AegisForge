# M2 基线确认与风险评估报告 (`M2_BASELINE_AND_RISK_REPORT.md`)

- **分支**：`feat/phase2-m2-ue5-runtime-integration`（派生自 `feat/phase2-m1-game-data-foundation @ fb265790058976418c0a88293f37d0d0f88ca96f`）
- **状态**：`PASS`

---

## 1. 基线快照核验

| 基线检查项 | 实测结果 | 状态 |
|---|---|---|
| M1 最终 HEAD | `fb265790058976418c0a88293f37d0d0f88ca96f`（与 M1 终验报告完全一致） | `PASS` |
| 工作区状态 | 洁净（0 modified, 0 untracked） | `PASS` |
| Active Release Pointer | `rel_m1_copy_aligned_v1`（`manifest_sha256 = 8f58cb6b181531e1...`，`bundle_sha256 = 3e6fb492dfe528df...`） | `PASS` |
| UE 5.9 引擎安装 | `D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe` 存在 | `PASS` |
| 受保护对象 | `apps/liaozhai_combat_kernel/`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/`、`data/aegisforge_dev.db` | M2 全程零修改 |

---

## 2. 识别的核心工程风险与缓解措施

| 风险 ID | 风险描述 | 严重度 | M2 缓解措施 |
|---|---|---|---|
| `M2-R1` | UE 5.9 嵌入式 Python 3.13 缺失 `pydantic` 等后端包，若 Adapter 引用 `apps/forge_backend` 将在引擎启动时崩溃 | 高 | `runtime_release_adapter.py` 100% 纯标准库编写，并用 AST 单元测试强制断言零 `apps.forge_backend` 导入 |
| `M2-R2` | JSON 序列化空格/换行/浮点表示差异导致 UE5 计算的 `bundle_sha256` 与 M1 不一致 | 高 | Manifest 与实体文件直接对原始字节算 SHA-256；`bundle_sha256` 严格逐项复刻 M1 NFC+排序+整数浮点归一化算法，并用实盘 `rel_m1_copy_aligned_v1` 交叉验证 |
| `M2-R3` | UE5 卡牌贴图 `T_CARD_EmberSlash.uasset` 中烘焙的文字为旧版 `×2`，仅更新数据层可能让肉眼仍看到旧卡图文字 | 中 | 在现有 `RiftTableHUD` 悬停/选中检视层实时渲染来自 `RuntimeCardEntity` 的权威 `card_id`、`desc_zh`（显示 `×1.65`）、数值与 `release_id`，不擅自重烘全部 UE5 纹理资产（重烘归属后续资产流水线） |
| `M2-R4` | 无头 `UnrealEditor-Cmd.exe` 不能产出交互式图形窗口截图 | 中 | 实跑 `UnrealEditor-Cmd.exe` 实机验证记录真实命令行、退出码与 Output Log；交互式 GUI PIE 截图严格如实标注 `NOT_RUN`（绝不造假） |
| `M2-R5` | 改动 `rift_table_game.py` 引入回归破坏现有 220 项测试或战斗逻辑 | 高 | 最小侵入式修改（仅数据入口 + HUD 溯源），不改 `resolve_card_on_target` 或 `liaozhai_combat_kernel`，全量重跑 `pytest` 回归 |
