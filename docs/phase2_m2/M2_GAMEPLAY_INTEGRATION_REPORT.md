# M2 游戏本体 UI 与真实玩法接入报告 (`M2_GAMEPLAY_INTEGRATION_REPORT.md`)

- **改动文件**：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（提交 `c2a3e6a`、`224ae93`，总计仅 `+98 / -19` 行，占 4,330 行总体的 `2.2%`）
- **战斗核改动行数**：**`0` 行**（`apps/liaozhai_combat_kernel/resolver.py` 保持 `DIFF=0`）
- **状态**：`PASS`

---

## 1. 运行时启动加载与垂直切片接入点

1. **去硬编码路径**：移除 `rift_table_game.py:51-53` 全部 3 处 `D:/Workspace/AegisForge/...` 绝对路径，改为 `_UE_PROJECT_DIR = Path(__file__).resolve().parents[5]` + `_CONTENT_REGISTRY = RuntimeContentRegistry(project_dir=_UE_PROJECT_DIR)`。
2. **启动加载与 Fail-Closed**：`RiftTableRuntime.__init__` 启动时调用 `_ensure_release_loaded(force_reload=True)`，将 M1 `rel_m1_copy_aligned_v1` 的完整溯源 JSON 写入 UE 5.9 Output Log（`[AegisForgeRelease] Loaded M1 Active Release: ...`），显式绑定 `self.vertical_slice_card = self.content_registry.get_vertical_slice_card()`（`CARD_EmberSlash`），并注入 `self.catalog`。若校验失败则记录 `unreal.log_error` 并保持 Fail-Closed，不静默降级至未验证旧目录。
3. **版本追溯接口**：新增 `RiftTableRuntime.get_release_provenance_summary()`，可供 HUD、调试脚本及未来 Agent 随时核验当前运行局使用的 `release_id`、`manifest_sha256`、`bundle_sha256` 与 `vertical_slice_card_id`。

---

## 2. 现有游戏 UI 接入（非独立 Demo 页面）

直接复用 `RiftTableHUD.receive_draw_hud`（`rift_table_game.py:3439-3455, 3812-3827`）：
1. **顶栏状态条 Release 溯源徽章**：实时显示 `Release:rel_m1_copy_aligned_v1 | 8f58cb6b | 24卡`（若发布校验失败则红底显示 `RELEASE ERROR:<error_code>`）。
2. **手牌悬停/选中实时检视框**：复用现有 `UI_Frame_Tutorial` 卷轴框，在玩家悬停或选中任意手牌（含 `CARD_EmberSlash`）时实时渲染来自 `RuntimeCardEntity` 的权威字段：
   - 标题行：`【离火焚天斩】(CARD_EmberSlash)  费:1  攻:14  盾:0  效:MARK_FIRE`
   - 描述行：`造成14点离火伤害并挂【火印】。 火克金破防！对【木印】触发木生火×1.65！`（直接展示 M1 对齐后的 `×1.65` 文案，彻底克服旧烘焙贴图文字滞后问题）
   - 溯源行：`M1 Release: rel_m1_copy_aligned_v1 | Manifest: 8f58cb6b1815 | 【火行】克金 · 木生火×1.65`

---

## 3. 真实玩法与规则一致性实证

- **零复制战斗规则**：`rift_table_game.py:2152` 继续直接调用共享 `apps.liaozhai_combat_kernel.resolver.resolve_card_on_target`，并在垂直切片卡执行完毕后向 UE5 Output Log 写入结构化实机结算日志（`[AegisForgeRelease] Vertical slice card executed in gameplay: card_id=CARD_EmberSlash release_id=rel_m1_copy_aligned_v1 ...`）。
- **UE 5.9 引擎内真实执行结果（`m2_ue59_runtime_verify.py` 实测）**：
  - 对 Wave 1 `阴司纸人童`（`hp=22, shield=0, weakness=FIRE`）：触发弱点 `×1.25` 造成 `18` 点伤害，`hp: 22 → 4`，施加 `["FIRE"]`，与后端 `CanonicalGameDataLoader` 计算结果 100% 逐字段相等；
  - 对带 `["WOOD"]` 印记目标（`hp=60, stagger=5`）：触发木生火 `SHENG ×1.65` 造成 `23` 点伤害（`hp: 60 → 37`）并附加 `+5` 层灼烧，与 `CARD_EmberSlash` 对齐后的新文案完全一致！
