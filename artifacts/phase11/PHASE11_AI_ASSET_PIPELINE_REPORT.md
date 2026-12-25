# Phase 11 — AI 资产生产管线报告（AI Asset Production Pipeline Report）

- **项目**：AegisForge — Game #1《聊斋志异·五行铸剑》
- **阶段**：Phase 11 — AI-Native Game Asset Production & UE5 Integration
- **分支**：`feat/phase3-playable-vertical-slice`（基线 HEAD `d42be64`）
- **生成时间**：2026-12-18

---

## 1. 管线架构与 10 态状态机

本阶段在 `apps/forge_backend/agents/phase11_asset_pipeline.py` 落地了工业级 10 态 AI 资产生产状态机：

```text
REQUESTED -> PLANNED -> GENERATED -> PROCESSING -> QA_PENDING
                                                      ├── REJECTED (保留失败探针与返工日志)
                                                      └── APPROVED -> IMPORTED -> INTEGRATED -> RUNTIME_VERIFIED [-> RELEASED]
```

### 17 字段标准 `AssetContract`
所有生产资产与失败探针统一受 `AssetContract` 契约约束，包含：`asset_id`, `asset_type`, `game_id`, `visual_style`, `source_file`, `processed_file`, `target_engine`, `import_path`, `material_requirements`, `skeleton_requirements`, `animation_requirements`, `audio_event`, `gameplay_event`, `quality_status`, `version`, `approval_status`, `runtime_verified`，并附带完整 `state_history` 与 `qa_metrics`。

---

## 2. 真实生产批次与 QA 评测指标

评测输出持久化于 `data/phase11_asset_pipeline_eval.json`：

| 指标项 | 实测值 | 说明 |
|---|---|---|
| 总契约数 | 5 | 4 个正式生产资产 + 1 个保留的失败探针 |
| 正式资产 QA 一次通过率 | **4/4 (100.0%)** | 全部通过 POT 尺寸、4×1 帧切片前景占比与 Alpha 溢色检查 |
| 失败探针拦截准确率 | **true** | `ASSET_P11_BAD_PROBE`（300×177 非 POT + 第 3 帧空帧）准确拦截至 `REJECTED` |
| 返工/拦截事件记录 | **1** | 保留完整 `REJECTED:NON_POT_AND_EMPTY_FRAME` 状态链路 |
| 本地处理与 QA 总耗时 | **4113.84 ms** | 外部 Nano Banana 生成耗时（~18–25s/资产）已单独标注不混入本地计时 |
| 运行时实机状态推进 | **4/4 `RUNTIME_VERIFIED`** | 经 UE 5.9 D3D12 GUI PIE 实机验证后由验证脚本推进状态 |

---

## 3. 资产契约明细表

| Asset ID | 类型 | 目标引擎路径 | 尺寸 (POT) | SHA-256 (前12位) | 终态 |
|---|---|---|---|---|---|
| `ASSET_P11_BG_DEEP_MOUNTAIN` | `ENVIRONMENT_BACKDROP_2D_3D_STAGE` | `/Game/RiftTable/Textures/T_BG_DeepMountainMist` | 2048×1024 | `70beeb6c4342` | `RUNTIME_VERIFIED` |
| `ASSET_P11_CHAR_HERO_ANIM` | `CHARACTER_ANIM_SPRITE_SHEET_4X1` | `/Game/RiftTable/Textures/T_CHAR_Hero_AnimSheet` | 2048×512 | `66b27c996d76` | `RUNTIME_VERIFIED` |
| `ASSET_P11_CHAR_TREEDEMON_ANIM` | `CHARACTER_ANIM_SPRITE_SHEET_4X1` | `/Game/RiftTable/Textures/T_CHAR_TreeDemon_AnimSheet` | 2048×512 | `179f5ac20cf9` | `RUNTIME_VERIFIED` |
| `ASSET_P11_CHAR_BOSS_ANIM` | `CHARACTER_ANIM_SPRITE_SHEET_4X1` | `/Game/RiftTable/Textures/T_CHAR_BlackMountain_AnimSheet` | 2048×512 | `212d2beeaaa0` | `RUNTIME_VERIFIED` |
| `ASSET_P11_BAD_PROBE` | `SPRITE_SHEET_4X1` | `/Game/RiftTable/Textures/T_Probe_Rejected` | 300×177 (非POT) | — | `REJECTED` |

---

## 4. 工程诚实性声明

1. `approval_status` 在自动流程中保持 `PENDING_HUMAN_REVIEW`，未绕过人工审核伪造 `HUMAN_APPROVED`。
2. 角色动画采用 **HD-2.5D 4×1 UV 序列帧材质动画（`HD25D_UV_FRAME_RIG_4X1`）** 驱动 3D `StaticMeshActor`，未伪称为 3D 骨骼蒙皮（Skeletal Mesh / Rig / AnimBP）。
