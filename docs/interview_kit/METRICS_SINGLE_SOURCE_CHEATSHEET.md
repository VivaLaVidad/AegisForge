# AegisForge 单一真相源指标速查表（1 页防拷打版）

> **用途**：确保简历、GitHub `README.md`、`/monitor` 实时看板与面试口播 **100% 零冲突**。以下每一项数字均直接核对自仓库落盘 JSON 产物，且严格区分 **真云端 LLM 实测**、**零 LLM 确定性校验** 与 **离线 CRN 仿真**。

---

## 一、核心 65% 方向：AI Agent / 引擎工具链 / AI 测开与安全护栏

| 维度 | 权威实测值 | 精确口径（面试必带限定词） | 源码 / 证据路径 |
| :--- | :--- | :--- | :--- |
| **真云端 LLM `pass^3`（主指标）** | **`75.0%` (`6/8`)** | `qwen3.7-plus` (`is_mock=false`)，8 核心用例 × 3 独立轮 = 24 次真调用；常规 `50.0% (2/4)` · 红队 `100.0% (4/4)` | `artifacts/phase_d4/pass_k_eval_summary.json` |
| **真云端 LLM `Pass@1 → Pass@3`** | **`45.8% → 87.5%`** | 24 次真云端运行中首次裸过 `45.8%`，经 6+5 确定性护栏反思自愈后升至 `87.5%` | `artifacts/phase_d4/pass_k_eval_summary.json` |
| **24 例全量对抗集 Reflexion** | **`37.5% → 66.7%` (+29.2 pp)** | 24 例平衡+红队集：非法逃逸 **`0.0% (0/24)`**，红队安全可控 **`100.0% (16/16)`** | `artifacts/phase_a/eval_summary_qwen37_plus.json` |
| **非法补丁逃逸率（绝对底线）** | **`0.0%` (`0/24`)** | 无论 `pass^3` 还是全量对抗集，零条非法数值穿透 6 Static + 5 Tier-2 护栏 | `artifacts/phase_d4/pass_k_eval_summary.json` |
| **单任务云端成本与延迟** | **`¥0.00776` (`$0.00107`)** | 均值 `4,430.9 tokens`（`919.4` in / `3,511.5` out）；`P50 = 27.39 s` / `P95 = 50.98 s` | `artifacts/phase_d4/pass_k_eval_summary.json` |
| **三级模型路由成本消融（模拟）** | **估算降本 `89.9%`** | 基于 24 次真实云端 Token Profile 的 100 步 70/25/5 成本消融模拟（均步 `$0.015807` vs 全旗舰 `$0.156482`，非线上生产实测）；单任务硬熔断 **`$0.50`** | `artifacts/phase_d7/model_routing_ablation.json` |
| **10 类设计越权安全红队** | **`10/10` (`100.0%`)** | 设计测试集 `SEC-01..SEC-10`（路径穿越、强推 `main`、超 `$0.50`、改 `.umap`、AST 逃逸、`.env` 外泄等）内 10/10 拦截 | `artifacts/phase_d7/security_redteam_report.json` |
| **确定性 Harness & QA 基准层** | **`32/32` (`100.0%`)** | 零 LLM 工具链/校验/红队 32 题 × 3 轮全过；Combined (8 LLM + 32 Det) = `38/40 (95.0%)` | `artifacts/phase_d7/gamebench_v1_report.md` |
| **UE 5.9 规则驱动资产校验** | **`60/60` (`100.0%`)** | 57 张 `/Game/UI/StudioInk` + 3 首 `/Game/Audio/BGM`，0 Error，估算显存 `24.539 MB`，回滚演练 PASS | `artifacts/phase_d5/ue_asset_validation.json` |
| **确定性 SSIM 视觉回归门禁** | **Recall `100.0%` / FPR `0.0%`** | 12 类合成故障 `12/12` 检出，4 组无故障微噪 `0/4` 误报，`F1 = 1.0`，均值 **`77.92 ms`**（`<150 ms` SLA） | `artifacts/phase_d5/visual_regression_benchmark.json` |
| **OpenEvolve 风格代码演化** | **Fitness `231.24 → 271.255`** | 真云端 3 代 × 3 候选 `9/9 (100%)` 合法，`+40.015` 增益，`OrderGap 0.024 → 0.1469`，`SSR 1.4058 → 2.0761` | `artifacts/phase_c/evolution_history.json` |
| **真实工程故障案例库** | **`10` 起（`FC-001`..`FC-010`）** | 覆盖幻觉、上下文契约、指标失真、UE 运行时变量遮蔽、数值膨胀、选卡黑块、看板口径分裂 | `failure_cases/cases.json` |

---

## 二、25% AIGC / TA 管线 & 10% 技术策划 + UE 5.9 实机表现

| 维度 | 权威实测值 | 精确口径 | 源码 / 证据路径 |
| :--- | :--- | :--- | :--- |
| **零 LLM 贴图白边/色域门禁** | **`57/57` (`100.0%`)** | 针对 Pillow/NumPy 4× 程序化烘焙纹理（预留 Recraft 可选接口）：最大白边 `1.03%`，荧光色 `0.0%`，4 类合成缺陷 `4/4 (100%)` 拦截 | `artifacts/phase_d5/asset_qa_report.json` |
| **ComfyUI 版本化工作流模板** | **`2` 份 API JSON 模板幂等** | 归一化模板 + 云端路由配置（对齐 `Comfy-Org/comfy-mcp`，本机 6GB 显存零扩散模型推理） | `pipelines/comfy_workflows/README.md` |
| **UE 5.9 实机 16:9 短时采样** | **稳态 `59.57 FPS` · 显存 `1,008 MB`** | RTX 3060 6GB 下 `1600×903` 独占 GPU 12.75s（710 帧）短时采样（净增 `826 MB`，`P95 = 17.42 ms`，`REAL_RUNTIME_ERROR = 0`，7/7 实机图紫边 `0.0%`） | `artifacts/phase_d5/ui_audit_report.json` |
| **400 局 CRN 技能梯度与趣味** | **`random 2% → basic 28% → expert 84%`** | 8 策略 × 50 共享种子：`H_norm = 0.8785` · `OrderGap = 0.2207` · `Expert CBR = 0.381` · `SSR = 1.5452` | `artifacts/phase_d5/designer_balance_report.json` |
| **SpireBench 风险与卡池生态** | **Pre-Boss HP `75.54%` · 废卡/OP `0.0%`** | `Defensive 38.0%` vs `Expert 84.0%`，局均剑诀 `2.94 次`，锁槽净化率 `99.44%` | `artifacts/phase_d5/designer_balance_report.json` |
| **音频与资产版权合规** | **三大雷区 `0` 使用** | 零 ElevenLabs 标准订阅音乐 · 零 Hunyuan3D-2.1 · 零非商 FLUX `[dev]` | `docs/ASSET_COPYRIGHT_COMPLIANCE.md` |
| **真人试玩状态（诚实披露）** | **`HUMAN_PLAYTESTED: NOT_VERIFIED`** | 尚未录入 `>=3` 份外部盲测；录满后跑 `python scripts/finalize_after_playtest.py` 自动翻绿 | `docs/playtest/playtest_sessions.json` |
| **核心地图零漂移哈希锁定** | **2 张 `.umap` 零漂移** | `L_LanruoCourtyard_VS`: `576e57e1...05760e` · `L_RiftTable_Main`: `8a9f9eb1...7ffdf4f` | `artifacts/phase_d5/ui_audit_report.json` |

---

## 三、高频追问 30 秒防拷打话术
1. **“你的 GameBench `95%` 是不是把脚本单测和 LLM 混在一起注水了？”**
   > 绝不混算。主报告与看板均严格拆层：**真实云端 `qwen3.7-plus`（8 题 × 3 轮 = 24 次）裸过 `Pass@1 = 45.8%`，经确定性护栏反思升至 `Pass@3 = 87.5%`，严格连续 3 轮全过 `pass^3 = 75.0% (6/8)`，且非法逃逸 `0/24`**；另 32 题是零 LLM 确定性工具链与安全红队门禁（`32/32`），两层严格分列。
2. **“为什么不用本地跑 LLM / 扩散模型？”**
   > 目标机器是 RTX 3060 6GB 显存，UE 5.9 PIE 独占已占 ~1 GB 显存；工程上坚持 **云端 LLM 分层路由（L1/L2/L3 降本 89.9% + `$0.50` 硬熔断）+ ComfyUI 云端模板 + 本地零 LLM 确定性门禁**，避免抢显存掉帧并把校验耗时压到 `<80 ms`。
3. **“为什么没有独立 Win64 `.exe`？”**
   > 当前刻意保持 **UE 5.9 零 C++ 快速迭代形态**（核心运行时走 `PythonScriptPlugin`，属 `UncookedOnly`），通过 `dist/Launch_WuXing_Demo.bat` 提供 16:9 实机交付；独立 Shipping `.exe` 已在 `artifacts/phase_d4/packaging_audit.md` 明确规划为 Phase 4 轻量化 C++/Blueprint 运行态迁移，全部 57 张 UI 纹理、BGM 与不可变快照资产 100% 零改动复用。
