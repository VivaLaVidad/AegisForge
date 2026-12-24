# AegisForge Real Engineering Failure Cases (`failure_cases/`)

本目录沉淀了 AegisForge（《聊斋志异·五行铸剑》）在真实云端 LLM 接入、8-Bot CRN 仿真评测、UE 5.9 实机渲染、战间 UI 重构与前端观测验收中真实发生并根治的 **10 起高含金量工程故障**。所有案例均有可定位的源码、Trace 日志或实机截图证据，并原生接入 `Brain Monitor` (`/monitor` → `Failure Cases` 视图与 `GET /api/telemetry/failure-cases`)。

| Case ID | 类别 | 故障摘要 | 修复前后核心量化变化 | 详情 |
| :--- | :--- | :--- | :--- | :--- |
| `FC-001` | 幻觉与护栏 | `qwen3.7-plus` 1-indexed 波次实体幻觉（`enemy:wave1:画皮恶鬼`）触发静态实体门禁并经 Reflexion 自愈 | Pass@1 `37.5%` → Pass@3 `66.7%` (`+29.2 pp`)，非法逃逸 `0.0% (0/24)` | [FC-001.md](FC-001.md) |
| `FC-002` | 上下文工程 | Mini-AlphaEvolve 状态 Schema 契约不足导致 3/4 云端候选撞 AST/属性报错 | 候选有效率 `25% (1/4)` → `100% (4/4)` | [FC-002.md](FC-002.md) |
| `FC-003` | 评测失真 | `OrderGap = 0.0` 三处底层仿真键名/空汇聚/弱点复数错位排查 | `OrderGap 0.0` → `0.215`（策略深度达标） | [FC-003.md](FC-003.md) |
| `FC-004` | 引擎运行时 | UE 5.9 水系特效循环变量 `for s in range(18)` 遮蔽外层缩放系数 `s` 致 HUD 放大 17× + `FOX_FIRE` `NameError` | `REAL_RUNTIME_ERROR: 2 → 0`，HUD 越界违规 `violations=[]` | [FC-004.md](FC-004.md) |
| `FC-005` | 视觉管线 | 16:9 紫灰空边、偏方视口误验收与预烘焙 `UI_Banner_Break` 豆腐块 `□`/英文 `BREAK` 穿帮治理 | 紫边占比 `>12% → 0.0%`，6 卡零重叠 `min_gap=6.02px`，`□/BREAK` 清零 | [FC-005.md](FC-005.md) |
| `FC-006` | 数值与风险校准 | 「剑胚四相」上线引发数值膨胀（`basic=58%`、`expert=98%`、`Pre-Boss HP=100%`、局均 `7.64` 剑诀），经 400 局 CRN 与 SpireBench 诊断精准回调 | `basic 58% → 28%`，`expert 98% → 84%`，`Pre-Boss HP 100% → 75.5%`，`CBR 0.102 → 0.381`，剑诀 `7.64 → 2.94/局` | [FC-006.md](FC-006.md) |
| `FC-007` | 渲染架构与盲区 | 战间三选一选卡黑块遮盖卡画（遗漏 `card_tex=tex` 参数与回退），统一抽取 `draw_studio_card(...)` 并补齐 `d5_06/d5_07` 战间实机验收 | 选卡卡画加载率 `0% → 100% (3/3)`，实机 16:9 覆盖扩充至 `7/7` 全绿 | [FC-007.md](FC-007.md) |
| `FC-008` | UE 5.9 引擎调度 | `-ExecutePythonScript` 搭配 `-unattended` 致 PIE 回调注册后静默退出，切换 `-ExecCmds="py ..."` 稳定接管生命周期 | GUI PIE 采图成功率 `0% → 100% (7/7)`，0 进程残留 | [FC-008.md](FC-008.md) |
| `FC-009` | 确定性测试隔离 | `test_eval_30` 跨测试全局 PRNG 状态污染致全量回归偶发波动，注入固定种子与确定性边界 | 全量 `pytest` 连续多轮 `374/374 (100%)` 零抖动 | [FC-009.md](FC-009.md) |
| `FC-010` | 看板口径与前端 | Brain Monitor 首页/次页指标口径分裂（`CBR 0.24 vs 0.102`, `H=--`）与 `640px` 顶栏徽章遮挡 | 双页指标 `100%` 逐位一致，`640px` 重叠 `0 px²`，`REJECTED:0` 条宽 `0 px` | [FC-010.md](FC-010.md) |

结构化机器可读索引见 [`cases.json`](cases.json)。
