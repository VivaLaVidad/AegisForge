# Phase 13 — 《聊斋志异·五行铸剑》实机游戏验收报告

- **最终裁决**：**`PASS WITH LIMITATIONS`**
- **真人试玩状态**：**`HUMAN_PLAYTESTED = NOT_VERIFIED`**（尚未由用户亲自进游戏操作试玩）
- **引擎与地图**：Unreal Engine `5.9.0-61469031+++UE5+Release-5.9` · `/Game/RiftTable/Maps/L_LanruoCourtyard_VS`（同时兼容默认启动图 `/Game/RiftTable/Maps/L_RiftTable_Main`）
- **实机运行证据 JSON**：[phase13_pie_acceptance_evidence.json](file:///D:/Workspace/AegisForge/artifacts/phase13/phase13_pie_acceptance_evidence.json)

---

## 1. 同条件 Before vs After 视觉对比证据

- **同条件实机对比总览图**：[comparison_before_vs_after.png](file:///D:/Workspace/AegisForge/artifacts/phase13/comparison_before_vs_after.png)
- **Before（Phase 12.1 @ `4f6f48e`，真实 PIE）**：[01_before_wave1_ordinary_combat_p121.png](file:///D:/Workspace/AegisForge/artifacts/phase13/before/01_before_wave1_ordinary_combat_p121.png)
  - 白/绿方块低模 Mannequin 人偶、灰暗石板遮蔽背景、手牌堆叠、标题与血条重叠、脚下黄色线框圈。
- **After（Phase 13，真实未删改 UI 的 UE 5.9 D3D12 GUI PIE）**：
  1. **常态待机（Idle）**：[01_after_wave1_idle.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/01_after_wave1_idle.png) — 宋代工笔深山月夜古刹完整铺满，道剑天师、「荒祠狐魅」（独立分层大狐尾 + 裂纹青铜古铃）、阴司纸人童三者稳立青石地面，铭牌清晰零遮挡，底部 5 张手牌舒展无叠压。
  2. **观察蓄力（Observe / CastPeak F07）**：[02_fox_observe_telegraph.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/02_fox_observe_telegraph.png) — 狐耳后压、青目獠牙、裂纹青铜铃燃起青白旧金狐火。
  3. **狐火起手与扑斩（Prep Orbs + LungeSlash F09）**：[03_fox_fire_prep_orbs.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/03_fox_fire_prep_orbs.png) — 凌空弧形狐火扑斩与 3 枚环绕狐火精灵同步爆发，主角以纯水墨青玉护体响应（无黄色线框环）。
  4. **狐火命中与冲击波（Bezier 弹道 → Impact Burst）**：[04_fox_fire_trajectory_lunge.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/04_fox_fire_trajectory_lunge.png) — 青白旧金水墨圆相冲击波与火花在主角胸口爆发。
  5. **主角出牌命中与狐魅受击（HitReact F13）**：[06_fox_hit_react.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/06_fox_hit_react.png) — 实际出牌扣除能量 `3/3 -> 1/3`、造成多段伤害 `38/38 -> 20/38`、连击 `×1.00 -> ×1.06`，狐魅切换至捂胸踉跄受击姿态并触发 `SFX_P13_Fox_HitReact`。
  6. **狐魅死亡水墨消散（DeathDissolve F15）**：[07a_fox_death_kneel.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/07a_fox_death_kneel.png) — 跪倒落铃、墨烟与黄符狐毛升腾并平滑透明消散。
  7. **离场收尾**：[07_fox_death_dissolve.png](file:///D:/Workspace/AegisForge/artifacts/phase13/after/07_fox_death_dissolve.png) — 彻底离场，无残影、无空铭牌残留。
- **连续实机战斗动图（14 帧完整实机串行录制）**：[phase13_fox_spirit_combat.gif](file:///D:/Workspace/AegisForge/artifacts/phase13/video/phase13_fox_spirit_combat.gif)（原始帧序列位于 `artifacts/phase13/video/frames/frame_00..13.png`）

---

## 2. 战斗机制、事件流与实机音频验证结果

### 2.1 结构化战斗事件流（真实 UE 5.9 PIE 记录）
实机共记录 **10 条** 严格含 10 项字段（`event_id, event_type, source_id, target_id, position, direction, skill_id, animation_state, timestamp, sequence_number`）的结构化事件：
- `ENTITY_SPAWNED` → `FOX_OBSERVE_TELEGRAPH` → `FOX_FIRE_CAST_START` → `FOX_FIRE_PROJECTILE_LAUNCH` → `FOX_FIRE_IMPACT` → `ENTITY_HIT_REACT` → `ENTITY_DEATH`。
- 实际触发的「荒祠狐魅」状态覆盖全部 5 类核心状态：`['IDLE', 'OBSERVE', 'ATTACK', 'HIT_REACT', 'DEATH']`，覆盖 14 个独立动作帧索引 `[0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15]`（彻底超越 4 帧简单切换）。

### 2.2 专属音频实机播放验证
修正 UE 5.9 Python 音频接口为 `play_sound2d` / `spawn_sound2d` 后，实机 PIE 音频日志记录 **9/9 次调用全部 `played_in_ue5 = True`**：
- `AMB_SHRINE` (`STAGE_INIT`)
- `FOX_CHARGE` (`FOX_OBSERVE_TELEGRAPH` / `FOX_FIRE_CAST_START`)
- `FOXFIRE_SPAWN` (`FOX_FIRE_PROJECTILE_LAUNCH`)
- `FOXFIRE_FLIGHT` (`FOX_FLIGHT`)
- `FOXFIRE_IMPACT` (`FOX_FIRE_IMPACT`)
- `FOX_HIT` (`ENTITY_HIT_REACT`)
- `FOX_DEATH` (`ENTITY_DEATH`)
- 音频审听副本位于 [artifacts/phase13/audio/](file:///D:/Workspace/AegisForge/artifacts/phase13/audio/)，可供真人直接播放试听。

### 2.3 自动化回归与保护边界检查
- **Python 专项与核心回归测试**：`tests/test_phase13_fox_spirit_vertical_slice.py` + `test_phase4b` + `test_phase9` + `test_phase10` + `test_phase11` + `test_m2` + `test_liaozhai_combat_kernel_and_bugs` 共 **43 passed, 0 failed**（注：仅代表 Python 资产/状态机/规则验证，不等同于引擎渲染与真人手感验收）。
- **受保护路径核验**：`apps/liaozhai_combat_kernel/`、`apps/forge_backend/agents/config_gen_graph.py`、`data/releases/active_release.json`、`data/canonical/`、`ue5_rift_echoes/RiftEchoes.uproject` 全部 **`DIFF = 0`**；`data/aegisforge_dev.db` 修改时间维持 `2026-12-13 15:27:56` 未变动；用户原有 4 项未提交修改完整保留。

---

## 3. 已知局限与待验证项（为何裁决为 `PASS WITH LIMITATIONS`）

1. **`HUMAN_PLAYTESTED = NOT_VERIFIED`**：所有实机截图、连续动图与音频日志均由自动化驱动采集，尚需用户本人启动游戏试玩确认打击手感、节奏与音色听感。
2. **并发 GPU 负载下的帧率读数**：本次 PIE 录屏期间宿主机同时运行 4 个 `UnrealEditor.exe` 进程与 `CivilizationVI_DX12.exe`（6GB RTX 3060 显存高度紧张）并同步落盘 14 张 4MB PNG，实测 `avg_fps = 9.5` / `min_fps = 8.0`（`avg_frame_ms = 104.91 ms`）；需在关闭多余编辑器/游戏后复测单实例真实游玩帧率。
3. **音频仅验证引擎播放成功，未录制带音轨 MP4**：本机未安装 `ffmpeg`，连续实机动态演示为 14 帧 GIF（`phase13_fox_spirit_combat.gif`），8 条 WAV 音频已单独归档于 `artifacts/phase13/audio/` 供同步试听。
4. **范围边界**：本期按指令仅精做 **「荒祠狐魅」** 1 只标杆小怪并恢复其余角色既有高质量工笔 2.5D 呈现；树妖姥姥与黑山老妖的 16 帧多姿态重制待「荒祠狐魅」获用户最终认可后按同一管线推进。
5. **历史 Phase 3 字节数测试说明**：`tests/test_phase3_playable_slice_eval_harness.py::test_eval_01` 校验旧 `L_LanruoCourtyard_VS.umap` 历史字节数（127229 vs 当前用户编辑器脏文件 127866），因严禁回退或覆盖用户本地 `.umap`，该历史项按保护原则未做改写。
