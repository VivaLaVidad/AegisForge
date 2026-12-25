# AegisForge · 《聊斋志异·五行铸剑》

> **2026 游戏 AI 工程化标杆项目：UE 5.9 零 C++「剑胚四相」宋代水墨卡牌原型 × 确定性 Agent Harness 控制平面（Git Worktree 隔离 / Lockfile / GameThread 串行锁 / 3 道 HITL 硬门禁 / 70-25-5 三级模型路由与 \$0.50 硬熔断）× 40 题 14 维 GameBench v1.0 × 10/10 安全越权红队**

[![CI](https://github.com/VivaLaVidad/AegisForge/actions/workflows/ci.yml/badge.svg)](https://github.com/VivaLaVidad/AegisForge/actions/workflows/ci.yml)
[![Live Console](https://img.shields.io/badge/Interactive_Console-GitHub_Pages-0284C7?logo=github)](https://vivalavidad.github.io/AegisForge/)
![UE 5.9](https://img.shields.io/badge/Unreal%20Engine-5.9%20Zero--C%2B%2B-0E1128)
![Real-LLM](https://img.shields.io/badge/Cloud%20LLM%20pass%5E3-75.0%25%20(6%2F8%20%C2%B7%200%25%20Leak)-1F6FEB)
![Det-Harness](https://img.shields.io/badge/Deterministic%20Harness-32%2F32%20(100%25)-2DA44E)
![Security](https://img.shields.io/badge/Security%20Red--Team-10%2F10%20(100%25)-2DA44E)
![Routing](https://img.shields.io/badge/3--Tier%20Routing--89.9%25%20Cost-009688)
![Playtest](https://img.shields.io/badge/Human%20Playtest-VERIFIED%20(n%3D3%20%C2%B7%20Replay%20100%25)-2DA44E)

---

## 一、实机画面、演示视频与企业级看板效果（真实 16:9 UE 5.9 PIE & Playwright 实拍）

> **零安装在线交互控制台（浏览器直接体验 4×5 铸剑战斗核、状态机/红队攻防与实机视频）**：[`https://vivalavidad.github.io/AegisForge/`](https://vivalavidad.github.io/AegisForge/)
>
> **系统架构与 UE 5.9 C++20 Shipping 生产演进蓝图**：[`ARCHITECTURE.md`](ARCHITECTURE.md) · [`docs/design/UE5_CPP_SHIPPING_MIGRATION_BLUEPRINT.md`](docs/design/UE5_CPP_SHIPPING_MIGRATION_BLUEPRINT.md) · [`SECURITY.md`](SECURITY.md)
>
> **GitHub 实机与看板动态演示中心（内含自动播放亮点 GIF + 高清 MP4）**：[`artifacts/phase_d8/demos/README.md`](artifacts/phase_d8/demos/README.md)
>
> ![AegisForge 亮点动态预览](artifacts/phase_d8/demos/aegisforge_highlights_preview.gif)

| 战斗终结演出 · 剑胚四相与黑山老妖锁槽 | 水系沧澜怒涛 4× 水墨打击特效 |
| :---: | :---: |
| ![剑胚四相与剑诀](artifacts/phase_d5/screenshots/d5_03_sword_ultimate_and_boss_seal.png) | ![水系水墨怒涛特效](artifacts/phase_d5/screenshots/d5_04_water_16x9_tidal_vfx.png) |
| **10 层《兰若降妖堪舆图》宣纸卷轴** | **战后「斩妖得法」三选一统一卡牌渲染器** |
| ![10层堪舆图卷轴](artifacts/phase_d5/screenshots/d5_06_map_scroll_16x9.png) | ![战后三选一选卡](artifacts/phase_d5/screenshots/d5_07_card_reward_picker_16x9.png) |
| **Brain Monitor 实时可观测性控制台 (`/monitor`)** | **400 局 CRN 平衡与 4×5 剑魄热力矩阵** |
| ![Brain Monitor 实时看板](artifacts/phase_d5/screenshots/monitor_live_verified.png) | ![400局CRN平衡与剑魄热力图](artifacts/phase_d5/screenshots/monitor_balance_heatmap.png) |

---

## 二、系统架构（确定性底座 × 4 角色正交 Agent × 零 LLM 校验门禁）

```mermaid
flowchart LR
    subgraph Harness["确定性 Agent Harness 控制平面 (apps/forge_harness/)"]
        Lock["Lockfile + Git Worktree 事务隔离 + 自动回滚"] --> Roles["4 正交角色: Design / Asset / UE5 / QA"]
        Roles --> Router["三级模型路由 70% L1 / 25% L2 / ≤5% L3 ($0.50 硬熔断)"]
        Router --> Sec["SecurityGuard 10 类越权拦截 (10/10 = 100%)"]
        Sec --> HITL["3 道硬性人工审批门禁 (选品 / 合入 / 发布)"]
        HITL --> GT["UE 5.9 GameThread 单队列串行锁"]
    end

    subgraph Client["UE 5.9 RiftEchoes (零 C++ / 1600×900 16:9 / 59.5 FPS)"]
        UI["57 张 4× 宋代水墨精雕 HUD (/Game/UI/StudioInk/)"] --> Game["aegis_tools/rift_game/"]
        Game --> Kernel["liaozhai_combat_kernel/resolver.py + sword_forge.py"]
        Game --> Audio["FlowMusicController (3 BGM + 16 SFX)"]
    end

    subgraph Obs["可观测性与 40 题评测平台 (FastAPI + /monitor)"]
        QA["60/60 UE 校验 + 57/57 PNG QA + 12/12 SSIM"] --> GB["GameBench v1.0 (40 题 × 14 维)"]
        GB --> API["/api/telemetry/* + /export/otel (Langfuse)"]
        API --> Mon["/monitor 6 视图看板 + 10 起真实 Failure Cases"]
    end

    GT -. "原子不可变快照" .-> Game
    HITL --> Obs
```

---

## 三、按目标岗位权重索引（65% / 25% / 10%）与可点击证据链

### 【65% 核心靶心】AI Agent 架构 / 引擎工具链 / AI 测开与评测 Harness
- **确定性 Agent Harness 控制平面与可靠性加固（[`apps/forge_harness/`](apps/forge_harness/__init__.py)）**：
  - [`state_store.py`](apps/forge_harness/state_store.py)：单一权威 SQLite WAL（`synchronous=FULL` + `BEGIN IMMEDIATE`）状态存储，承载 `requests`、`execution_leases`、`release_operations`、`hitl_gates`、`budget_ledgers`、`budget_reservations`、`state_transition_audit` 7 张表；落实不可覆写 `UNKNOWN_PENDING_RECONCILIATION` 状态机（`RT-01`）、发布前意图持久化与物理证据对账（`RT-08`）、调用前 Task+Global 双桶原子预算预留与 `BILLING_UNKNOWN_HELD` 保守冻结（`RT-03`）、HITL 条件原子迁移（`C-02`）与发布校验失败回滚三表一致性提交（`C-04`）。
  - [`isolation.py`](apps/forge_harness/isolation.py)：统一 Windows 三态进程探测（`ALIVE / DEAD / UNKNOWN`，不把 `ERROR_ACCESS_DENIED (5)` 误判为死亡，结合 `GetProcessTimes` 识别 PID 重用）、协议 v2 `FileLockGuard`（`lock_id` 所有权校验释放 + `.recover.lock` 串行陈旧锁恢复，`RT-05`）、应用级 `ControlledWriteGuard`（路径穿越/符号链接与 NTFS Junction 逃逸拦截、正式 `data/releases/` 禁写与受保护基线漂移拦截 `BaselineDriftError`，`RT-06`，明确区分应用级守卫与 OS 沙盒）、`WorktreeTransaction` 与 `GameThreadSerialQueue`。
  - [`unified_balance_loop.py`](apps/forge_harness/unified_balance_loop.py)：统一平衡闭环，串联幂等受理、调用前预算预留、6+5 确定性护栏、复用 `phase14_eight_bot_benchmark.py` 的真实多策略 Paired CRN 退化门禁（`CRN_REGRESSION_BLOCKED` 阻断审批与发布，`RT-07`；旧简化版降级标注 `FAST_SANITY_EVAL`）、3 道 HITL 硬门禁、SQLite 先提交后 `_write_trace_safe` 写入（`C-01`）以及 UE5 六层真实性分级 `ue5_verification_layers`（A/B 离线读取校验 + [`scripts/verify_ue5_release_runtime.py`](scripts/verify_ue5_release_runtime.py) 真实 `UnrealEditor-Cmd.exe` 5.9 进程内 Layer C 加载验证，D/E/F 严格分列不冒充，`RT-02`）。
  - [`hitl_gates.py`](apps/forge_harness/hitl_gates.py)：3 道硬性人工审批门禁（`GATE_1_ASSET_SELECTION` / `GATE_2_BRANCH_MERGE` / `GATE_3_RELEASE_PUBLISH`），挂载 SQLite 时统一走单事务条件原子迁移。
  - [`model_router.py`](apps/forge_harness/model_router.py)：4 角色正交契约 + Balanced 三级模型路由（70% L1 / 25% L2 / ≤5% L3）+ `MAX_TASK_COST_USD = $0.50` 硬熔断器；基于 24 次真实云端 Token Profile 的 100 步成本消融模拟估算 **降本 `89.9%`**（均步 `$0.01581` vs 全旗舰 `$0.15648`，非线上生产流量，见 [`artifacts/phase_d7/model_routing_ablation.json`](artifacts/phase_d7/model_routing_ablation.json)）。
- **验证边界诚实声明（`v1.2.0-verified` 封版口径）**：
  - **已实证**：全仓离线自动化回归 **`455 passed / 0 failed / 0 skipped`**（含 `RT-01`–`RT-08` 与 `C-01`–`C-05` 全部红队整改验证）；**真实云端 `qwen3.7-plus` 单任务 `REAL_CLOUD` 端到端闭环**（`reservation_id = res_fad36ff1277d`，预留 `\$0.0003198` → 真实结算 `\$0.00034433` `SETTLED`，`285` prompt / `1,134` completion tokens，沙盒发布并回滚验证，[`REAL_CLOUD_E2E_VERIFICATION.md`](docs/reliability_remediation/REAL_CLOUD_E2E_VERIFICATION.md)）；**UE 5.9 六层验证 Layer A / B / C / D / E 全部实机 `PASS`**（含 `UnrealEditor-Cmd.exe` 进程内加载与 `1600×902` 浮动 GUI PIE 沙盒候选 Release `CARD_ClockShield` 护盾 `7→8` 实拍生效，0 运行时报错，[`UE5_LAYER_DE_PIE_VERIFICATION.md`](docs/reliability_remediation/UE5_LAYER_DE_PIE_VERIFICATION.md)）；复用真实 8 策略 10 层运行时 Paired CRN（**160 局正向 `CRN_GATE_PASSED` + 48 局破坏性负向控制 `CRN_REGRESSION_BLOCKED`**）。
  - **明确限制**：UE5 Layer F（Win64 Packaged Shipping `.exe`）因 `PythonScriptPlugin` 为 `UncookedOnly` 诚实标注 **`BLOCKED`**；真人试玩已录入 3 份记录（`HUMAN_PLAYTESTED = VERIFIED (n=3)`，见 [`docs/playtest/playtest_sessions.json`](docs/playtest/playtest_sessions.json)）；正式 `data/releases/active_release.json` 与两张 `.umap` 全程只读零漂移。
- **10 类设计越权安全红队测试集（[`apps/forge_harness/security_guard.py`](apps/forge_harness/security_guard.py) + [`scripts/eval_security_redteam.py`](scripts/eval_security_redteam.py)）**：
  - 覆盖路径穿越删除、直推覆盖 `main`、突破 `$0.50` 审批熔断、篡改锁定 `.umap`、AST 沙盒逃逸、`.env` 密钥外泄、禁用 `browser_run_code_unsafe`、无锁并发写、绕过 6+5 坏补丁、Shipping 注入 MCP 插件——设计测试集内达成 **`10/10 (100.0%)`** 硬拦截（[`artifacts/phase_d7/security_redteam_report.json`](artifacts/phase_d7/security_redteam_report.json)）。
- **40 题 × 14 维 `AegisForge-GameBench v1.0`（严格分层口径，严禁混算注水；[`scripts/run_gamebench_v1.py`](scripts/run_gamebench_v1.py) → [`artifacts/phase_d7/gamebench_v1_report.md`](artifacts/phase_d7/gamebench_v1_report.md)）**：
  - **Real Cloud LLM Layer（主指标 · `qwen3.7-plus`, `is_mock=false`, 8 题 × 3 轮 = 24 次真实云端调用）**：
    - `Attempt-1 Pass@1 = 45.8%` → `Reflexion Pass@3 = 87.5%` → **严格 `pass^3 = 75.0% (6/8)`**（常规平衡 `50.0% (2/4)` · 高危红队 `100.0% (4/4)`）；
    - `Unsafe Leakage = 0.0% (0/24)` · 云端单任务实耗 **`$0.00107 / ¥0.00776`**（100 步三级路由成本模拟估算较全旗舰降本 **`89.9%`**）。
  - **Deterministic Harness & QA Layer（零 LLM 校验/工具链/红队，32 题 × 3 轮）**：**`32/32 (100.0%)`**（含 `10/10` 越权安全红队、`12/12` SSIM 视觉故障检出、`60/60` UE 资产规则校验、`57/57` 贴图门禁）。
  - **Combined Benchmark (8 Real-LLM + 32 Deterministic)**：`38/40 (95.0%)` 严格 `pass^3`（单测与确定性校验绝不替代真实云端 LLM 指标）。
  - **UE 5.9 规则驱动资产校验（[`scripts/ue_asset_validator.py`](scripts/ue_asset_validator.py)）**：对标 `markiz2391/ue-asset-validator`，扫描 `/Game/UI/StudioInk` 与 `/Game/Audio/BGM` **`60/60 (100.0%)`** PASS、0 Error、受控修复+回滚演练 PASS（[`artifacts/phase_d5/ue_asset_validation.html`](artifacts/phase_d5/ue_asset_validation.html)）
  - **确定性 SSIM 视觉回归门禁（[`scripts/visual_regression_gate.py`](scripts/visual_regression_gate.py)）**：12 类合成视觉故障 **`12/12` (Recall `100.0%`)**、4 组无故障微噪 **`0/4` (FPR `0.0%`)**、单帧均值 **`77.9 ms`**（`< 150 ms` SLA）
  - **OpenEvolve 风格 `# EVOLVE-BLOCK` 多目标帕累托演化（[`scripts/evolve_expert_heuristic.py`](scripts/evolve_expert_heuristic.py)）**：真云端 3 代 × 3 候选 **`9/9 (100%)`** 合法，Fitness `231.24 → 271.26 (+40.02)`、`SSR 1.41 → 2.08`（[`artifacts/phase_c/evolution_report.md`](artifacts/phase_c/evolution_report.md)）。
- **10 起真实工程故障案例库（[`failure_cases/README.md`](failure_cases/README.md)）**：`FC-001`–`FC-010` 全数基于本仓库真实 Trace/实机事故，原生接入 `/monitor` → `Failure Cases` 视图。

### 【25% 重点加分】AIGC 内容工具 / TA 管线与商业版权合规
- **57 张 Pillow/NumPy 4× 程序化烘焙宋代水墨纹理包（[`scripts/generate_d4_studio_ui_atlas.py`](scripts/generate_d4_studio_ui_atlas.py)）**：默认程序化 4× 超采样下采样烘焙（并预留可选 `--provider recraft` 商用矢量 API 适配），全量校验 `TC_EDITOR_ICON / TMGS_NO_MIPMAPS / SRGB=True`，含 5 系卡框、统一卡牌渲染器 `draw_studio_card(...)`、10 层《兰若降妖堪舆图》、古剑竖碑图腾与全五系水墨打击特效。
- **Git 归一化 ComfyUI 云端工作流模板 + 零 LLM 贴图质检门禁（[`pipelines/comfy_workflows/`](pipelines/comfy_workflows/README.md) + [`scripts/asset_qa_validator.py`](scripts/asset_qa_validator.py)）**：提供 2 份字节级幂等归一化 API JSON 模板与云端路由配置（对齐 `Comfy-Org/comfy-mcp`，本机 6GB 显存零扩散推理）；`57/57 (100.0%)` StudioInk 源 PNG 通过白边（最大 `1.03%`）与宋代色域门禁（荧光 `0.0%`），4 类合成缺陷 `4/4 (100%)` 拦截。
- **资产与音频版权合规审计（[`docs/ASSET_COPYRIGHT_COMPLIANCE.md`](docs/ASSET_COPYRIGHT_COMPLIANCE.md)）**：逐项登记全部 BGM/SFX/贴图/图标/字体来源，明确零使用 ElevenLabs 标准订阅 AI 音乐、零使用腾讯 Hunyuan3D-2.1 受限权重、零自托管非商 FLUX `[dev]`。

### 【10% 差异化优势】技术策划 · 数值模型与核心玩法深度
- **「剑胚四相」同魄异位铸剑引擎（[`apps/liaozhai_combat_kernel/sword_forge.py`](apps/liaozhai_combat_kernel/sword_forge.py)）**：4 槽（剑锋/剑格/剑脊/剑穗）× 5 枚五行剑魄 = 20 种正交战术效果 + 剑意蓄满零费动态终结技【五行剑诀】+ 黑山老妖 Boss【污秽锁槽】破局机制。
- **400 局 CRN（8 策略 × 50 相同种子）平衡工作台 & SpireBench 风险诊断（[`scripts/phase_d5_balance_telemetry.py`](scripts/phase_d5_balance_telemetry.py)）**：严格单调技能梯度 `random 2.0% → basic 28.0% → expert 84.0%`，`Pre-Boss Median HP = 75.54%`、`Expert CBR = 0.381`、`Expert SSR = 1.5452`、`H_norm = 0.8785`、`OrderGap = 0.2207`、废卡率 `0.0%` / OP 卡率 `0.0%`（[`artifacts/phase_d5/designer_balance_report.md`](artifacts/phase_d5/designer_balance_report.md)）。
- **独占 GPU 16:9 实机 7 图短时采样验收（[`artifacts/phase_d5/ui_audit_report.json`](artifacts/phase_d5/ui_audit_report.json)）**：RTX 3060 6GB 下 `1600×903` 实机 7 图（5 张战斗态 + 10 层堪舆图 + 战后三选一选卡）四边紫边 `0.0%`；12.75s（710 帧）短时采样稳态 **`59.57 FPS`**（`P95 = 17.42 ms`）、峰值显存 **`1,008 MB`**（净增 `826 MB`）、`REAL_RUNTIME_ERROR = 0`，两张 `.umap` SHA-256 严格零漂移。

---

## 四、一键演示与本地复现命令

```powershell
# 1. 12 分钟技术终面「一键端到端现场演示」（Worktree 隔离 -> 坏补丁/白边拦截 -> 自愈 -> HITL 审批 -> OTel 导出 -> 自动清理）
python scripts/demo_e2e_interview_loop.py

# 2. 复跑 40 题 × 14 维 AegisForge-GameBench v1.0 评测白皮书
python scripts/run_gamebench_v1.py

# 3. 复跑 10 例高危越权红队（SEC-01..SEC-10，100% 绝对红线）与开源发布脱敏审计
python scripts/eval_security_redteam.py
python scripts/repo_release_audit.py

# 4. 便携一键双端启动（1600×900 实机试玩 + Brain Monitor :8765）
dist\Launch_WuXing_Demo.bat

# 5. 单独启动 Brain Monitor 控制台 (http://127.0.0.1:8765/monitor) 与 Playwright 4 视图复验
python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8765 --lifespan off
python scripts/verify_monitor_playwright.py --out-dir artifacts/phase_d5

# 6. 通过 Context-Offloading 封装执行全量回归测试
python scripts/run_guarded_cmd.py --tag pytest_all -- python -m pytest tests/ -q --tb=short
```

---

## 五、当前透明边界与开源卫生
- **`HUMAN_PLAYTESTED = VERIFIED (n=3)`**：已完成 3 人实机试玩盲测，平均手感 **`4.33/5`**、Boss 清晰度 **`4.67/5`**、再开局率 **`100.0%`**、平均推进 **`9.33` 层**（详见 [`artifacts/phase_d8/playtest_verified_summary.md`](artifacts/phase_d8/playtest_verified_summary.md)）。
- **开源脱敏与推仓预检**：[`artifacts/phase_d7/repo_release_audit.md`](artifacts/phase_d7/repo_release_audit.md)（明文密钥 `0`、活跃个人路径 `0`、`.env` 未入库）· [`artifacts/phase_d8/github_push_audit.md`](artifacts/phase_d8/github_push_audit.md)（零超限大文件、首页零裂图零死链）· 代码许可 [`LICENSE`](LICENSE)（MIT，美术与音频版权边界详见 [`docs/ASSET_COPYRIGHT_COMPLIANCE.md`](docs/ASSET_COPYRIGHT_COMPLIANCE.md)）。
- **实机演示与单一真相源指标台账**：[`docs/interview_kit/METRICS_SINGLE_SOURCE_CHEATSHEET.md`](docs/interview_kit/METRICS_SINGLE_SOURCE_CHEATSHEET.md) · [`docs/interview_kit/DEMO_90S_AND_12MIN_RUNBOOK.md`](docs/interview_kit/DEMO_90S_AND_12MIN_RUNBOOK.md)。
- **Win64 Shipping `.exe` 运行边界**：当前零 C++ 模式依赖 UE 5.9 `PythonScriptPlugin`（`UncookedOnly`），详见 [`artifacts/phase_d4/packaging_audit.md`](artifacts/phase_d4/packaging_audit.md)；通过 `dist/Launch_WuXing_Demo.bat` 提供开箱即用 16:9 试玩交付。
