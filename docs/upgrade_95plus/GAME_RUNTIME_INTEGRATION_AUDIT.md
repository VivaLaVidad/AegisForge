# AegisForge 游戏运行时接入与全链路审计报告

## 一、端到端数据与控制链路追踪（源码级定位）

```text
[离线/触发源] 400 局 CRN 遥测 (scripts/phase_d5_balance_telemetry.py)
       │
       ▼
[提案与校验] LLMBalanceReflexionRunner + BalancePatchValidator (apps/forge_backend/agents/phase14_balance_agent.py)
       │        + 5 Tier-2 不变量 (phase_b_tier2_guardrails.py)
       ▼
[不可变发布] ContentReleaseManager (apps/forge_backend/game_data/release/release_manager.py)
       │        生成 snapshots/<release_id>/{card_catalog.json, liaozhai_bestiary.json, liaozhai_events.json, manifest.json}
       │        仅更新隔离通道指针 channels/<channel>_active_release.json（绝不擅改 active_release.json）
       ▼
[UE 5.9 加载] RuntimeContentRegistry.load_active_release() (ue5_rift_echoes/.../aegis_tools/runtime_release_adapter.py:926-1080)
       │        纯 stdlib（零第三方依赖），依次验证：
       │        Pointer 字段与正则 → Manifest 原始字节 SHA-256 → PUBLISHED & PASSED 状态
       │        → Schema 版本 (liaozhai-game-data-v1) → 单文件 SHA-256 → Canonical Bundle SHA-256
       │        → RuntimeCardFactory 字段白名单/范围校验 → 原子切换快照（失败保留 Last-Known-Good，冷启动 Fail-Closed）
       ▼
[UE 5.9 实机运行] RiftTableRuntime (ue5_rift_echoes/.../aegis_tools/rift_table_game.py)
       │        绑定玩家输入（1-6/鼠标选牌、Tab 10层堪舆图、战后三选一统一 draw_studio_card、空格结束回合）
       ▼
[共享确定性战斗核] resolve_card_on_target / apply_damage_to_enemy (apps/liaozhai_combat_kernel/resolver.py)
       │        + SwordForgeState 四槽五魄 (apps/liaozhai_combat_kernel/sword_forge.py)
       ▼
[闭环回流] 运行日志 / UI 审计快照 (artifacts/phase_d5/ui_audit_report.json) / 400 局 CRN 回归 → 下一轮 Agent 诊断
```

---

## 二、5 层验证矩阵（严格区分验证深度，绝不混称）

| 验证层级 | 验证内容 | 当前状态 | 真实证据路径 | 诚实限制 |
| :--- | :--- | :---: | :--- | :--- |
| **L1：Python 单元与仿真层** | 共享战斗核 `resolver.py` / `sword_forge.py`、400 局 8 策略 CRN、6+5 护栏、Harness 隔离/安全/HITL、FastAPI 接口 | **VERIFIED** | `artifacts/logs/20261224_203535_pytest_d8_final_closeout.log` (`387 passed, 0 failed`)、`artifacts/phase_d5/designer_balance_report.json` | 属离线 Python 确定性验证，不代表 UE5 渲染表现 |
| **L2：Release 完整性与故障隔离层** | `ContentReleaseManager` 生成不可变快照 + `runtime_release_adapter.py` SHA-256/Schema 强校验 + 损坏包 Fail-Closed + Last-Known-Good 回退 | **VERIFIED** | `runtime_release_adapter.py:217-1080`、M1/M2 Release 校验与篡改单测 | 默认官方指针 `rel_m1_copy_aligned_v1` 锁定不动；候选版本通过 `AEGISFORGE_RELEASE_CHANNEL=phase15` 隔离加载 |
| **L3：UE 5.9 编辑器资产与依赖层** | AssetRegistry 依赖图谱导出（62 资产）+ 规则驱动资产校验（57 StudioInk 纹理压缩/NoMipmaps/SRGB + 3 BGM SoundWave） | **VERIFIED** | `artifacts/phase_d4/ue_asset_deps.json`、`artifacts/phase_d5/ue_asset_validation.json` (`60/60 PASS, 0 Error`) | 需在 UE 5.9 编辑器 Python 环境内执行 |
| **L4：UE 5.9 实机 PIE 运行与视觉层** | `1600×903` 16:9 实机加载 `L_LanruoCourtyard_VS.umap`、7 屏核心流程截图（`d5_01..d5_07`，含战斗/选卡/10 层堪舆图）、H.264 720p 录屏演示、短时性能采样 | **VERIFIED (Short-Session PIE)** | `artifacts/phase_d5/ui_audit_report.json`（`59.57 FPS` 稳态，`1,008 MB` 峰值显存，`REAL_RUNTIME_ERROR=0`）、`artifacts/phase_d8/demos/demo_ue5_live_gameplay.mp4` | 1. 性能采样仅 `12.75s`（710 帧），非长时商业压测；2. 属于 Editor PIE / `-game` 模式，非独立 Shipping `.exe` |
| **L5：独立打包分发与真人盲测层** | Win64 独立 Shipping `.exe` 分发 + `n >= 3` 外部真人 Think-Aloud 盲测 | **NOT_VERIFIED / BOUNDARY_BLOCKED** | `artifacts/phase_d4/packaging_audit.md`、`docs/playtest/playtest_sessions.json` (`0` 份真实记录) | 1. UE 5.9 零 C++ 下 `PythonScriptPlugin` 属于 `UncookedOnly`，无法直接打进 Shipping `.exe`；2. 4 份 `SP-001..SP-004` 为明确标注的 `Synthetic Playtest Records`，不可计入真人试玩 |

---

## 三、UE 5.9 零 C++ 运行边界诚实声明

1. **为什么坚持零 C++？**：本机环境定位单人 RTX 3060 6GB 显存快速验证 AI Agent 工具链与玩法原型，避免 Visual Studio C++ 工具链编译阻塞与商业插件依赖。
2. **明确的技术代价**：`PythonScriptPlugin` 与 `ModelContextProtocol` 均属 Editor/UncookedOnly 模块（`security_guard.py:17` 已在 `SEC-10` 中强制拦截任何将其打入 Shipping 包的配置）。因此当前可交付形态是 **UE 5.9 Editor 便携试玩脚本 (`dist/Launch_WuXing_Demo.bat`) + 完整 PIE 运行演示**，若要打包独立商业 `.exe`，需将 `rift_table_game.py` 运行时渲染层迁移至 Blueprint/C++，而 `runtime_release_adapter` JSON 契约与后端 Harness 架构可直接复用。
