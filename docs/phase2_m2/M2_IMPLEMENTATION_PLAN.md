# M2 最小可行实施方案 (`M2_IMPLEMENTATION_PLAN.md`)

- **开发分支**：`feat/phase2-m2-ue5-runtime-integration`
- **垂直切片目标卡**：`CARD_EmberSlash`（离火焚天斩）
- **状态**：已核准执行

---

## 1. 分步实施与小步提交计划

1. **Commit 1 — `docs(m2): add UE5 integration architecture audit`**：交付 6 份只读架构审计与方案文档。
2. **Commit 2 — `feat(m2): add runtime release locator`**：
   - 在 `ue5_rift_echoes/Config/DefaultGame.ini` 增加 `[/Script/AegisForge.ReleaseSettings]`（`ReleasesRoot=../data/releases`、`VerticalSliceCardId=CARD_EmberSlash`）；
   - 新建纯标准库 `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py`，实现 `ReleaseErrorCode`、`ReleaseLocator`（零 `D:\Workspace\AegisForge` 硬编码）。
3. **Commit 3 — `feat(m2): add manifest integrity verification`**：实现 `ManifestIntegrityVerifier` 12 项完整校验与分阶段加载耗时采集（`LoadTimingMetrics`）。
4. **Commit 4 — `feat(m2): add canonical card runtime adapter`**：实现冻结 `RuntimeCardEntity` DTO、17 项状态枚举校验、危险键拦截与具备 Last-Known-Good 保护的 `RuntimeContentRegistry`。
5. **Commit 5 — `feat(m2): load canonical card into game runtime`**：在 `rift_table_game.py` 中移除开发机绝对路径硬编码，接入 `RuntimeContentRegistry` 启动加载、结构化 `unreal.log` 溯源输出与 `CARD_EmberSlash` 权威实体绑定。
6. **Commit 6 — `feat(m2): integrate canonical card with existing gameplay`**：在 `RiftTableHUD.receive_draw_hud` 现有界面中展示实时 Release 溯源徽章与悬停/选中卡牌的运行时权威详情（含 `card_id`、`desc_zh` `×1.65`、费用/伤害/状态、`release_id`），复用现有 `resolve_card_on_target` 执行路径。
7. **Commit 7 — `test(m2): add runtime integration regression tests`**：新增 `tests/test_m2_ue5_runtime_adapter.py` 覆盖单测、全部 10 类故障注入与共享规则一致性，执行全量 `python -m pytest tests/ -v`。
8. **Commit 8 — `docs(m2): add runtime integration validation evidence`**：在真实 `D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe` 中运行 `ue5_rift_echoes/Tools/m2_ue59_runtime_verify.py` 实测并采集性能与日志证据，交付全部剩余 M2 验收文档。

---

## 2. 保护边界声明

- 严禁修改：`apps/liaozhai_combat_kernel/`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/` 已有快照、`data/aegisforge_dev.db`、`RiftEchoes.uproject`（保持 Zero-Compiler）。
- 不启动 M3/M4/M5，不接 LLM，不重构 4,251 行游戏本体。
