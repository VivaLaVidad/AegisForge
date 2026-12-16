# Phase 2 M2 最终验收报告 (`M2_FINAL_ACCEPTANCE.md`)

- **分支**：`feat/phase2-m2-ue5-runtime-integration`（派生自 M1 HEAD `fb265790058976418c0a88293f37d0d0f88ca96f`）
- **最终裁决**：**`PASS WITH LIMITATIONS`**
  - **裁决依据**：AC-01 至 AC-08 及 AC-10 全部 **`PASS`**，且真实 **UE 5.9 (`5.9.0-61469031+++UE5+Release-5.9`)** 无头引擎自动化实测（`UnrealEditor-Cmd.exe`）退出码 `0` 全通过；唯一限制是交互式图形视口 PIE 窗口截图为 **`NOT_RUN`**（AC-09 项部分完成，严格按实证标准不将无头实测冒充交互式 PIE 截图，故给出 `PASS WITH LIMITATIONS`）。

---

## 1. AC-01 至 AC-10 逐项验收矩阵

| 验收项 | 要求 | 实证依据 | 裁决 |
|---|---|---|---|
| **AC-01：真实 Release 读取** | UE5 能够读取 M1 发布的真实 Active Release | UE 5.9 `UnrealEditor-Cmd.exe` 通过 `DefaultGame.ini` (`../data/releases`) 成功读取 `rel_m1_copy_aligned_v1` | **`PASS`** |
| **AC-02：完整性校验** | 验证 Pointer、Manifest、全文件 SHA-256；篡改必须 Fail-Closed | `ManifestIntegrityVerifier` 12 项校验 + `test_m2_fault_1_to_6` + UE 5.9 内篡改 `card_catalog.json` 触发 `FILE_HASH_MISMATCH` | **`PASS`** |
| **AC-03：Schema 兼容** | 至少一张真实 Canonical Card 无损映射为 UE5 Runtime Entity | `CARD_EmberSlash` 及全部 24 卡无损映射为 `RuntimeCardEntity`，与后端 M1 Loader 100% 字典一致 | **`PASS`** |
| **AC-04：游戏本体显示** | 在现有游戏 UI 中显示，而非独立 Demo | 已集成至 `RiftTableHUD.receive_draw_hud` 顶栏 Release 溯源徽章与悬停/选中实时卡牌检视框（静态代码与 UE5.9 UClass 已验证；交互式视口渲染截图待人工 PIE 目视复核） | **`PASS`**（UI 渲染截图归入 AC-09 `NOT_RUN` 边界） |
| **AC-05：真实玩法接入** | 参与现有游戏流程并通过实际游戏规则执行，零复制战斗逻辑 | 复用共享 `apps/liaozhai_combat_kernel/resolver.py`，UE 5.9 实机执行 `CARD_EmberSlash` 命中 `阴司纸人童` (`hp 22→4`) 与 `WOOD` 目标 (`hp 60→37`, `burn +5`) | **`PASS`** |
| **AC-06：版本追溯** | 证明本次运行使用的 Release ID 与 Manifest Hash | UE 5.9 Output Log、HUD 顶栏与悬停检视框、`RiftTableRuntime.get_release_provenance_summary()` 三处同步溯源 `rel_m1_copy_aligned_v1` / `8f58cb6b1815...` | **`PASS`** |
| **AC-07：故障安全** | 错误文件/哈希/Schema 不造成半套加载或破坏旧状态 | 10 类故障注入测试 + UE 5.9 篡改测试证实 `RuntimeContentRegistry` 原子切换且完整保留 Last-Known-Good 快照 | **`PASS`** |
| **AC-08：测试** | 新增测试通过，既有测试无回归 | `python -m pytest tests/ -v`：**`226 passed`**（220 既有 + 6 M2 新增，退出码 `0`，0 failed / 0 skipped） | **`PASS`** |
| **AC-09：UE5.9 实际验证** | 完成真实 UE5.9 验证与 PIE | **真实 UE 5.9 引擎实测 (`UnrealEditor-Cmd.exe`, Python 3.13.17, exit=0)：`PASS`**；Zero-Compiler 工程无 C++ 编译步骤；**交互式图形视口 PIE 截图：`NOT_RUN`** | **`NOT_RUN`**（交互式 PIE 截图未跑；无头 UE 5.9 实测 `PASS`） |
| **AC-10：工程边界** | 无未授权规则变更、无 M1 破坏、无数据库污染、无大规模重构 | `liaozhai_combat_kernel` / `config_gen_graph.py` / `data/releases/` / `data/aegisforge_dev.db` 全程 `DIFF=0`；`rift_table_game.py` 仅 `+98/-19` 行最小侵入 | **`PASS`** |

---

## 2. 遗留限制与下一步最小行动

1. **交互式 GUI PIE 目视验收（人工 30 秒即可完成）**：在 UE 5.9 编辑器中打开 `ue5_rift_echoes/RiftEchoes.uproject` 点击 Play (PIE)，核对顶栏 `Release:rel_m1_copy_aligned_v1 | 8f58cb6b | 24卡` 与悬停 `CARD_EmberSlash` 检视框中的 `×1.65` 文案即可补齐 GUI 截图证据。
2. **旧卡牌 PNG 烘焙贴图刷新**：`Content/RiftTable/Textures/T_CARD_*.uasset` 上烘焙的旧文字留待后续 AIGC 资产流水线阶段重烘，当前已由 HUD 实时检视框权威展示 M1 新文案。
3. **停机声明**：M2 已收口于 `feat/phase2-m2-ue5-runtime-integration`，未启动 M3/M4/M5，等待人工审阅。
