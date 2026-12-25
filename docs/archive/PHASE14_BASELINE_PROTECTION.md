# Phase 14 Stage A — 视觉成果不可回退基线保护与回归防火墙

- **保护目标**：冻结并永久保护《聊斋志异·五行铸剑》已获用户认可的传统志怪 2.5D 视觉成果（《深山妖境》月夜古刹舞台、宋代工笔主角、16 帧「荒祠狐魅」及全部历史高质工笔资产、材质、卡牌 UI、专属音频），杜绝后续任何玩法升级或 Agent 迭代造成视觉退步。
- **基线标识**：`VISUAL_QUALITY_BASELINE`
- **建立时间**：2026-12-18

---

## 1. Git 历史链实证核验（严禁假设，已逐条校验）

通过 `git rev-parse --verify` 与 `git merge-base --is-ancestor` 核实，当前分支 `feat/phase3-playable-vertical-slice` 上所有历史视觉提交属于**同一条连续线性提交链**：

| 阶段 | 提交短哈希 | 完整 SHA | 是否为当前 HEAD 祖先 | 说明 |
|---|---|---|---|---|
| Phase 11 | `763c4da` | `763c4da5eb14680bf5d6c192d53441bf4afa0d0d` | `True` | 原创《深山妖境》背景与资产状态机 |
| Phase 12 | `b81e0b3` | `b81e0b3c0c65586a796c5a9656d8e00319ee8378` | `True` | 中景视差、GPU HitFlash/Aura/Dissolve、动态光照 |
| Phase 12.1 | `4f6f48e` | `4f6f48e7f4912cde6d89b0ea90e2c2bde91a1fb9` | `True` | 低模 Mannequin 3D 试验（已由用户明确淘汰，作为反面回归样本） |
| **Phase 13（当前认可视觉基线）** | **`d81a44a`** | **`d81a44a027b05459450638fa2aaefc9dd4e4576a`** | **`True (HEAD)`** | 传统志怪 2.5D 舞台复兴 + 16 帧「荒祠狐魅」+ 4 阶段狐火 VFX + 8 专属音频 |

### 已建立的独立只读保护层
1. **只读附注 Git Tag**：`visual-baseline-approved` → 锁定指向 `d81a44a027b05459450638fa2aaefc9dd4e4576a`（创建前已核验不存在同名标签，未覆盖任何历史标签 `baseline-2026-12-14`）。
2. **独立备份分支**：
   - `backup/phase12-b81e0b3` → 锁定指向 `b81e0b3`（独立备份历史 Phase 12 节点）
   - `backup/phase13-visual-baseline-d81a44a` → 锁定指向 `d81a44a`（独立备份当前认可的 Phase 13 完整视觉基线）
3. **未提交用户文件完整保护**：以下 4 个原有用户工作区修改保持未触碰、未暂存、未回退：
   - `artifacts/phase4/phase4b/pie_isolated_skip_check.json`
   - `ue5_rift_echoes/Config/DefaultEngine.ini`
   - `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap`
   - `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap`
4. **当前正式 Release 完整锁定**：
   - 指针文件：`data/releases/active_release.json`
   - 当前 `active_release_id`：`rel_m1_copy_aligned_v1`（`content_version=1.0.1-copy-aligned`，`manifest_sha256=8f58cb6b181531e1edb2856ad77c6f36ffbdd1c4860d540c9504093460a91bc9`，`bundle_sha256=3e6fb492dfe528dfbe1ff07bfdddabc3476c7622fd779e739e5deb6683b96853`）。

---

## 2. 149 项关键资产 SHA-256 不可变清单

完整机器可读清单已落盘于：[visual_baseline_sha256_manifest.json](file:///D:/Workspace/AegisForge/artifacts/phase14/visual_baseline/visual_baseline_sha256_manifest.json)

| 保护分类 | 保护级别 | 资产数量 | 覆盖范围 |
|---|---|---|---|
| `legacy_gongbi_and_ui_raw` | **严格不可变（Hash+分辨率锁定）** | 84 | 主角与全套聊斋工笔立绘、`T_BG_DeepMountainMist_P11.png`、24+ 卡牌插画、五行 VFX、UI 皮肤框与按钮 |
| `phase13_fox_spirit_raw` | **严格不可变（Hash+分辨率锁定）** | 14 | 「荒祠狐魅」16 帧 4×4 图集、分层大狐尾、立绘、8 帧狐火 VFX、冲击环、落地水墨影、8 条专属 WAV |
| `phase13_ue5_textures` | **严格不可变（Hash 锁定）** | 7 | `/Game/RiftTable/Textures/Phase13/*.uasset` |
| `phase13_ue5_audio` | **严格不可变（Hash 锁定）** | 8 | `/Game/RiftTable/Audio/Phase13/*.uasset` |
| `phase13_ue5_materials` | **严格不可变（Hash 锁定）** | 30 | `M_Liaozhai_*`、`M_P13_*`、`MI_P13_*`、`MI_CHAR_*`、`MI_BG_*`、`M_HD25D_*` |
| `tracked_entry_files` | **锁定 / 变更审计** | 6 | `active_release.json`、`RiftEchoes.uproject`、`resolver.py`（不可变）；启动 `.bat`、`init_unreal.py`、`phase13_liaozhai_25d_stage.py`（哈希追踪） |
| **合计** | — | **149** | **其中 143 项核心视觉/材质/音频资产严格禁止删除、覆写或降分辨率** |

---

## 3. 锁定视觉基线截图（`VISUAL_QUALITY_BASELINE`）

全部 4 张基线截图均采集自真实未删改 UI 的 UE 5.9 D3D12 GUI PIE（地图 `/Game/RiftTable/Maps/L_LanruoCourtyard_VS`，固定机位 `loc=(0, 960, 210)`、`rot=(roll=0, pitch=-4, yaw=-90)`、`FOV=46°`）：

1. [wave1_idle_baseline.png](file:///D:/Workspace/AegisForge/artifacts/phase14/visual_baseline/screenshots/wave1_idle_baseline.png) — 第一波常态待机构图基线
2. [fox_observe_baseline.png](file:///D:/Workspace/AegisForge/artifacts/phase14/visual_baseline/screenshots/fox_observe_baseline.png) — 狐魅观察蓄力（F07）基线
3. [fox_fire_lunge_baseline.png](file:///D:/Workspace/AegisForge/artifacts/phase14/visual_baseline/screenshots/fox_fire_lunge_baseline.png) — 狐火起手与扑斩（F09）基线
4. [fox_death_dissolve_baseline.png](file:///D:/Workspace/AegisForge/artifacts/phase14/visual_baseline/screenshots/fox_death_dissolve_baseline.png) — 死亡水墨消散（F15）基线

---

## 4. 自动化视觉回归门禁与实测证明

- **门禁工具**：[phase14_visual_regression_gate.py](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Tools/phase14_visual_regression_gate.py)
- **自动化门禁测试**：[test_phase14_baseline_protection.py](file:///D:/Workspace/AegisForge/tests/test_phase14_baseline_protection.py)
- **阻断条件**（任一触发即返回退出码 `2` 并阻止 Release）：
  1. 任意受保护不可变资产被删除或 SHA-256 发生变化；
  2. 任意受保护 PNG 分辨率低于基线；
  3. Git Tag `visual-baseline-approved` 或备份分支丢失；
  4. 候选实机截图相对基线出现分辨率下降、清晰度梯度下降（`< 72%`）、色板直方图漂移（余弦 `< 0.85`）、荧光过曝（`neon_pixel_ratio` 异常）或构图结构相关性退化（`< 0.72`）。
- **验证命令与结果**：
  - `python ue5_rift_echoes/Tools/phase14_visual_regression_gate.py --check` → `gate_passed: true`, `checked_immutable_assets: 143`, `checked_baseline_shots: 4`, `violations_count: 0`
  - `python -m pytest tests/test_phase14_baseline_protection.py -v` → **2 passed**（已双向验证：**对当前认可基线放行，且对 Phase 12.1 廉价低模截图准确触发 `passed=False` 拦截阻断！**）

> **晋升规则**：后续所有新视觉/UI 资产必须以新增路径或独立版本加入，**严禁直接覆盖原始认可图片**；仅在同条件前后实机对比通过门禁且获用户明确批准后，方可升级新基线。
