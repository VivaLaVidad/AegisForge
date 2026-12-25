# M1-0 基线冻结与游戏实体数据清单 (`M1_BASELINE_AND_DATA_INVENTORY.md`)

- **分支**：`feat/phase2-m1-game-data-foundation`（派生自 `feat/phase1.5-hardening` 归档提交 `cc5d465295cf522666df762a75e8f2b05266c18c`）
- **基线提交**：`4047ab71959d95d7f42e376d3cd2efea540fb737`（`chore(m1): establish baseline and data inventory`）
- **状态**：`PASS`（基线数据已完整冻结并校验 SHA-256，受保护路径 `DIFF=0`）

---

## 1. Git 文档归档与分支基线

| 项 | 验证值 | 状态 |
|---|---|---|
| Phase 1 独立审计报告归档 (`docs/phase1_independent_audit/`) | 9 份文件已提交于 `cc5d465`（docs-only commit） | `PASS` |
| Phase 1.5 Stage C 报告归档 (`docs/phase1_5_hardening/stage_c_independent_review/`) | 6 份文件已提交于 `cc5d465`（docs-only commit） | `PASS` |
| 原 Phase 1 的 10 份历史报告 (`PHASE1_*.md`) | 位于外部 Artifact 目录，未擅自导入仓库 | `NOT_VERIFIED`（外部归档，已如实记录） |
| `main` / `feat/phase0-foundation` / `feat/phase1-copilot-orchestrator` / `feat/phase1.5-hardening` | 全部完整保留，未执行 `reset`/`rebase`/`force push` | `PASS` |
| M1 开发分支 | `feat/phase2-m1-game-data-foundation` | `PASS` |

---

## 2. 真实游戏实体数据清单（实证核验）

| 实体类型 | 真实数量 | 历史来源 | M1 规范数据源（Canonical） | 运行时读取位置 | 校验方法 | 状态 |
|---|---:|---|---|---|---|---|
| 卡牌 (`CardEntitySpec`) | **24** | `ue5_rift_echoes/RawAssets/card_catalog.json` + 旧 `card_art_renderer.py` 硬编码 | `data/canonical/card_catalog.json` → `data/releases/active_release.json` | 后端：`CanonicalGameDataLoader`（`card_art_renderer.py`、`balance_auditor.py`、`copilot/tools.py`、`crn_simulator.py`）；UE5 端保留 `ue5_rift_echoes/` `DIFF=0`（M5 接入） | Pydantic 严格 Schema + `rules.py` + 无损 Round-Trip | `PASS` |
| 波次 (`WaveSpec`) | **5** | `data/liaozhai_bestiary.json` | `data/canonical/liaozhai_bestiary.json` → `data/releases/active_release.json` | `CanonicalGameDataLoader.load_bestiary_waves()` | `BestiaryCatalogSpec` + 波次编号连续性校验 | `PASS` |
| 妖魔实例 (`EnemyEntitySpec`) | **10**（10 个不重名实例，分布在 5 波中） | `data/liaozhai_bestiary.json` | 同上 `liaozhai_bestiary.json` | 同上 | 17 项真实字段严格校验（不强加 `enemy_id`/`boss`） | `PASS` |
| 奇遇事件 (`EncounterSpec`) | **4**（共 12 个选项，每事件 3 选项） | `data/liaozhai_events.json` | `data/canonical/liaozhai_events.json` → `data/releases/active_release.json` | `CanonicalGameDataLoader.load_events()` | `EventsCatalogSpec` + 选项结构校验 | `PASS` |

---

## 3. 冻结基线快照与 SHA-256 指纹

冻结清单落盘于 `data/canonical/baseline_snapshot.json`，并固化为不可变基线快照 `data/releases/snapshots/rel_m1_baseline_v0/`：

| 实体文件 | 基线 SHA-256 (`rel_m1_baseline_v0`) | 修正文案后 SHA-256 (`rel_m1_copy_aligned_v1`) |
|---|---|---|
| `card_catalog.json` | `b4e2f9ddb302c945361260df9d4e133a9eef9b0e10381209a131defbeba191b8` | `4572ed9719663f1d4a2a6d77c7486547996735bffa406b43fc3042dd5d141f6f` |
| `liaozhai_bestiary.json` | `8c6de454886fe7fd60574c9b32d380c41b223754408e45181dbc7aae55686dd6` | `8c6de454886fe7fd60574c9b32d380c41b223754408e45181dbc7aae55686dd6`（未变） |
| `liaozhai_events.json` | `baae3fcb548716e0e49faf5e7a26a70ab3d152e7ce148d8ba3eac430cc36be24` | `baae3fcb548716e0e49faf5e7a26a70ab3d152e7ce148d8ba3eac430cc36be24`（未变） |
| **Canonical Bundle SHA-256** | `daefc4e86041dd751133869835e2d390ec6b9c1ad8c6b045c12b71ecb4c522ee` | `3e6fb492dfe528dfbe1ff07bfdddabc3476c7622fd779e739e5deb6683b96853` |

---

## 4. 旧仿真器基线指标（实证复核，纠偏历史声明）

在当前共享战斗核 `apps/liaozhai_combat_kernel/resolver.py` 下重新运行旧版 `run_liaozhai_balance_audit(runs=500, seed=2026)`：

| 指标 | 实测真实值 | 历史口头声明 | 审计结论 |
|---|---:|---:|---|
| `runs` / `seed` | `500` / `2026` | `500` / 未指明 | 已精确锁定种子 |
| `baseline_win_rate` | **`0.9680` (96.8%)** | 声称 `52.0%` | **历史声明与当前共享内核实测严重不符**：0 劫在当前规则下过易，~50% 通关率实际出现在 **3 劫（48.92%）** |
| `post_patch_win_rate` | **`0.9540` (95.4%)** | 未说明 | `hp_scale=1.15` 自动提案后微降 1.4% |
| `avg_waves_cleared` | **`4.97`** | 未说明 | 几乎全员通关 5 波 |
| `difficulty_curve_score` | **`77`** | 声称 `81/100` | 真实实测为 `77` |
| `audit_sha256` | `9e02a8ab2dd2188f` | 无 | 可完整复现 |

---

## 5. 文案与真实战斗公式基线漂移摘要

在 `rel_m1_baseline_v0` 上运行 `validate_game_data_bundle` 共检出 **9 处文案漂移**（分布于 **7 张卡牌**），详见 `M1_CARD_FORMULA_COPY_AUDIT.md`：
- 7 张卡文案写五行相生 `×2`，真实 `resolver.py:194` 为 **`×1.65`**；
- `CARD_ClockShield` 写 `火生土再+10盾`，真实 `resolver.py:203` 为 **`+8盾`**；
- `CARD_AnvilTemper` 写 `水生木回8血`，真实 `resolver.py:211-212` 为 **`回6血并抽1牌`**；
- `CARD_EarthQuake` 写 `破防值×2`，经查 `break_power=2`（默认值 1，`resolver.py:247`），**属实，不修改**。
