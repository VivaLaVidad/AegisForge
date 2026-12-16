# M2 游戏运行时数据与玩法执行链路审计 (`M2_GAME_RUNTIME_FLOW_AUDIT.md`)

- **目标文件**：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/rift_table_game.py`（4,251 行）与 `apps/liaozhai_combat_kernel/resolver.py`
- **状态**：`PASS`（已完整追踪从数据读取 → 手牌绘制 → 出牌结算 → 共享战斗核执行的全链路）

---

## 1. 四层职责清晰边界

| 层次 | 真实代码位置 | 当前职责 | M2 改造策略 |
|---|---|---|---|
| **A. 数据生产与发布端** | `apps/forge_backend/game_data/` (`CanonicalGameDataLoader`, `ContentReleaseManager`) | 产出严格校验的不可变快照 `data/releases/snapshots/<id>/` 与原子指针 `active_release.json` | 保持 M1 协议零破坏 |
| **B. 数据校验与适配端（M2 新增）** | `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` | **零后端依赖**定位、校验 Pointer/Manifest/SHA-256/Schema，构造只读 `RuntimeCardEntity` 与 `RuntimeContentRegistry` | M2 核心新建 |
| **C. 共享战斗规则内核** | `apps/liaozhai_combat_kernel/resolver.py` | 唯一权威战斗结算函数 `resolve_card_on_target`、`apply_damage_to_enemy`、`resolve_burn_tick` | **严禁修改，零复制** |
| **D. UE 5.9 玩法运行与表现端** | `rift_table_game.py` (`RiftTableGameMode`, `RiftTableController`, `RiftTableRuntime`, `RiftTableHUD`) | 启动加载、选流派、10 层地图、出牌动画、HUD 绘制、调用共享 `resolve_card_on_target` | 最小侵入接入 `RuntimeContentRegistry` 与 HUD 溯源 |

---

## 2. Python 模拟端与 UE5 运行端的规则一致性真相

经源码实证（`rift_table_game.py:37-40, 2119` 与 `crn_simulator.py:29-37, 344`）：
- **不存在双份战斗公式**：UE 5.9 运行端 `rift_table_game.py` 与 M1 仿真端 `crn_simulator.py` **直接调用同一个纯 Python 共享战斗内核 `apps.liaozhai_combat_kernel.resolver.resolve_card_on_target`**。
- **真正的不一致来自数据源**：仿真端已读 M1 `rel_m1_copy_aligned_v1`（`木生火×1.65`），而 UE5 端仍读 `ue5_rift_echoes/RawAssets/card_catalog.json`（`木生火×2`）。
- **结论**：只要 UE5 端通过独立的 `runtime_release_adapter.py` 从 M1 Active Release 加载并校验实体，即可在不复制任何战斗公式的前提下，彻底消除两端数据分叉！

---

## 3. 单卡垂直切片选型：`CARD_EmberSlash`（离火焚天斩）

| 评估维度 | `CARD_EmberSlash` 实证表现 |
|---|---|
| 首回合即刻可见 | 剑修（`SWORD`）初始牌组含 2 张、符师（`TALISMAN`）含 1 张，进入第 1 波即可直接出现在手牌并参与出牌 |
| 肉眼可验证 M1 新版本 | 旧 `RawAssets` 文案为 `木生火×2`，M1 `rel_m1_copy_aligned_v1` 文案为 `木生火×1.65`，UE5 HUD 一眼即可证明数据来自 M1 Release |
| 覆盖全部核心战斗规则 | `cost=1`, `damage=14`, `element="FIRE"`, `target="SINGLE_ENEMY"`, `apply_status="MARK_FIRE"`；对第 1 波 `阴司纸人卒`（`weakness="FIRE"`, `hp=36`, `shield=6`）触发弱点 `×1.25` 与破盾结算，对带 `WOOD` 印目标触发木生火 `×1.65` + 5 灼烧 |
| UE5 资产齐备 | `Content/RiftTable/Textures/T_CARD_EmberSlash.uasset` 与 `MI_CARD_EmberSlash.uasset` 已存在于工程内 |
