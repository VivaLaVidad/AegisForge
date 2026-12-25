# AegisForge 封版里程碑进度（v1.2.0-verified）

> **当前基线状态**：`v1.2.0-verified`（与 `README.md` 及主干最新实证记录保持单一真相源同步）

## 1. 核心验证矩阵（Verification Matrix）

| 验证维度 | 状态 | 关键量化证据与产物路径 |
| :--- | :---: | :--- |
| **全仓自动化回归测试** | `VERIFIED` | **`455 passed / 0 failed / 0 skipped`**（含 `RT-01..RT-08` 可靠性加固与 `C-01..C-05` 闭环验证） |
| **确定性 Agent Harness 底座** | `VERIFIED` | `SQLite WAL` + `BEGIN IMMEDIATE` 7 表状态机、Windows 三态进程防重用探测、`ControlledWriteGuard`、`Git Worktree` 沙盒、3 道硬性 HITL 门禁与物理证据对账 |
| **真实云端 E2E 计费结算闭环** | `VERIFIED` | `qwen3.7-plus` `REAL_CLOUD` 单任务端到端实证（`res_fad36ff1277d`，预留 `$0.0003198` → 实结 `$0.00034433 SETTLED`，285 prompt / 1,134 completion tokens） |
| **安全红队越权基线（SEC-01~10）** | `VERIFIED` | **`10/10` 越权攻击 100% 拦截**（零 LLM 规则护栏 Fail-Closed 阻断路径穿越、保护分支变更、预算溢出、AST 逃逸与密钥外泄） |
| **GameBench v1.0 分层评测（40 题）** | `VERIFIED` | 云端 `qwen3.7-plus` 严格 **`pass^3 = 75.0%`（6/8）**、24 例对抗 **`0/24` 逃逸**（`Pass@1 37.5% → Pass@3 66.7%`）；确定性层 **`32/32`（100%）**；综合 **95.0%（38/40）** |
| **UE 5.9 实机链路（Layer A–E）** | `VERIFIED` | `UnrealEditor-Cmd.exe` 进程内无头校验（Layer C）+ `1600×900` 浮动 PIE 沙盒候选 Release 热更实拍生效（`CARD_ClockShield` 7→8；历史采样 `59.57 FPS / ~1,008 MB VRAM / 0 runtime errors`） |
| **AIGC 资产质检与规则回滚器** | `VERIFIED` | `60/60` UE 资产规则校验回滚器、`57/57` 4× 超采样宋代水墨贴图零 LLM 白边/色域质检、Git 幂等归一化 ComfyUI 工作流模板 |
| **400 局 CRN 数值平衡与退化门禁** | `VERIFIED` | 8 策略 × 50 种子（400 局）CRN 成对仿真 + `FC-006` 数值膨胀回调（`random 2.0% → basic 28.0% → expert 84.0%`，`Pre-Boss HP 75.5%`），叠加 `160` 正向 + `48` 负向 CRN 退化阻断门禁 |
| **SSIM 视觉回归与监控看板** | `VERIFIED` | 12 类渲染/UI 故障 **`12/12` 检出（`0/4` 误报，`77.9 ms/帧`）**；Playwright `/monitor` Brain Monitor 看板一致性与紧凑视口回归通过 |
| **真实人类试玩评估** | `VERIFIED` | **`HUMAN_PLAYTESTED = VERIFIED (n=3)`**（详见 `docs/playtest/playtest_sessions.json`：平均手感 `4.33/5`、Boss 机制清晰度 `4.67/5`、重开意愿 `100%`、平均推进层数 `9.33`） |
| **实机演示视频与动图中心** | `VERIFIED` | 实机战斗、10 层堪舆图、选卡渲染与 Brain Monitor 演示已归档至 `artifacts/phase_d8/demos/README.md` |
| **开源合规与敏感信息审计** | `VERIFIED` | `0` 明文密钥、`0` 个人本地绝对路径泄露，资产版权审计详见 `docs/ASSET_COPYRIGHT_COMPLIANCE.md` |

## 2. 透明工程架构边界（Documented Engineering Boundaries）

- **UE5 Layer F（Win64 Shipping 独立 `.exe` 打包）**：**`BLOCKED`（符合架构预期）**
  - **根因说明**：当前 Zero-C++ 原型架构在运行时依赖 UE 5.9 官方 `PythonScriptPlugin` 与 `ModelContextProtocol`（引擎官方模块属性均为 `UncookedOnly` / Editor-Only），且 `SecurityGuard`（`SEC-10`）已显式阻断实验性/编辑器插件进入 Shipping 清单。
  - **生产演进路径**：面向非技术策划分发或商业化上线时，可将共享纯 Python 战斗与配置校验内核下沉为独立本地 Sidecar 服务（FastAPI/gRPC）或将核心算子迁移至 C++ `UObject` / 数据驱动 `DataTable`，保留 Python Agent Harness 专职运行于 Editor 与 CI/CD 研发管线。
