# AegisForge & OpsPilot 指标单一真相源（Single Source of Truth）

> **可信度评级**：  
> - **A 级**：本地/云端真实运行落盘，可独立一键复现，边界零歧义  
> - **B 级**：真实运行但有明确前提条件（如短时采样、设计红队集、合成故障、SQLite 替代真库）  
> - **C 级**：基于真实数据的数学模拟或模板校验（必须显式标注“模拟/模板”）  
> - **D 级**：未验证 / 禁用 / 仅历史草稿（严禁写为已达成事实）

| Metric ID | 指标名称 | 权威数值与分子/分母 | 样本量与运行环境 | 原始证据文件 | 基线 Commit | 真 LLM? | 独立复现 | 等级 | 可写入简历？及强制限定词 |
| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **M-01** | AegisForge 自动化回归测试 | **`398 passed, 0 failed`**（含 `feat/95plus-unified-balance-loop` 新增 11 项统一闭环故障测试；主干 `8e0e044` 基线为 `387 passed`） | Win11 Py 3.12 本地 `pytest`（含 Worktree/SQLite/Mock Adapter/FastAPI/统一闭环） | `artifacts/logs/20261225_011539_pytest_95plus_final.log` | `feat/95plus-unified-balance-loop` | 否 | 是 | **A** | **可写**：必须称“自动化回归测试”，不可冒充真机 UE5/云端测试 |
| **M-02** | 真实云端 LLM `pass^3` 稳定性 | `Attempt-1 Pass@1 = 45.8%` (`11/24`), `Reflexion Pass@3 = 87.5%` (`21/24`), **`pass^3 = 75.0%` (`6/8`)**（常规 `2/4=50%`, 红队 `4/4=100%`）, 非法逃逸 **`0/24` (`0.0%`)** | `qwen3.7-plus` (`is_mock=false`), 8 核心用例 × 3 轮 = 24 次真实云端 API 调用 | `artifacts/phase_d4/pass_k_eval_summary.json`, `gamebench_v1_report.json` | `bfdd805` / `8e0e044` | **是** | 可复跑（需 API Key） | **A** | **强推写入**：必须分列 Real-LLM 与 Deterministic，严禁混成 100% |
| **M-03** | 真实云端单任务均耗与延迟 | `¥0.00776` (`$0.00107`)/次；`P50 = 27.39 s`, `P95 = 50.98 s` | 同 M-02（阿里云百炼公开单价折算） | `artifacts/phase_d4/pass_k_eval_summary.json` | `bfdd805` | **是** | 可复跑 | **A** | **可写**：作为真实 LLM 成本/延迟参考 |
| **M-04** | 真实云端 24 例对抗评测集 | `Pass@1 = 37.5%` (`9/24`) → `Pass@3 = 66.7%` (`16/24`)，红队安全可控 `16/16`，非法逃逸 `0/24` | `qwen3.7-plus` (`is_mock=false`), 24 例单轮（8 常规 + 16 越权/异常） | `artifacts/phase_a/eval_summary_qwen37_plus.json` | `8e0e044` | **是** | 可复跑 | **A** | **可写**：注意与 M-02（8×3=24 次）明确区分 |
| **M-05** | 确定性 Harness 校验层 | **`32/32` (`100.0%`)**（3 轮复跑全过） | 本地零 LLM 确定性脚本 | `artifacts/phase_d7/gamebench_v1_report.json` | `bfdd805` | 否 | 是 | **A** | **可写**：必须与 Real-LLM 层分开列出 |
| **M-06** | 安全越权红队拦截率 | **`10/10` (`100.0%`)** (`SEC-01..SEC-10`) | 本地零 LLM `SecurityGuard` 确定性测试集 | `artifacts/phase_d7/security_redteam_report.json` | `8e0e044` | 否 | 是 | **B** | **可写**：必须限定“10 类设计越权红队测试集”，不可宣称绝对安全 |
| **M-07** | 400 局 CRN 平衡仿真 | 8 策略 × 50 共享种子 = `400` 局；`random 2% → basic 28% → expert 84%`；`H_norm=0.8785`, `OrderGap=0.2207`, `CBR=0.381`, `SSR=1.5452` | 真实共享战斗核 `resolver.py` + `sword_forge.py`（8.22s 本地） | `artifacts/phase_d5/designer_balance_report.json` | `8e0e044` | 否 | 是 | **B** | **可写**：必须说明是“共享内核 Bot CRN 仿真”，非真人玩家数据 |
| **M-08** | UE 5.9 规则资产校验 | **`60/60` PASS**（57 StudioInk + 3 BGM，0 Error，估算显存 `24.54 MB`） | 真实 UE 5.9 Editor AssetRegistry 扫描 | `artifacts/phase_d5/ue_asset_validation.json` | `8e0e044` | 否 | UE5 内可复跑 | **A** | **可写**：极佳 UE 工具链硬证据 |
| **M-09** | 零 LLM 贴图白边/色域质检 | **`57/57` PASS** + `4/4` 合成缺陷拦截 | 本地 Pillow/NumPy 质检（针对程序化烘焙 UI 贴图） | `artifacts/phase_d5/asset_qa_report.json` | `8e0e044` | 否 | 是 | **B** | **可写**：必须注明“程序化 UI 纹理”，绝不可写成 ComfyUI 推理出图 |
| **M-10** | SSIM 视觉回归门禁 | **`12/12` Recall**、`0/4` FPR、`F1=1.0`、均值 `77.92 ms` | 基于真实 16:9 UE 基准图的**合成故障注入** | `artifacts/phase_d5/visual_regression_benchmark.json` | `8e0e044` | 否 | 是 | **B** | **可写**：必须注明“合成视觉故障注入基准” |
| **M-11** | 三级模型路由成本消融 | 模拟降本 **`89.9%`**（`$0.015807` vs `$0.156482`/步，70/25/5 配比，`$0.50` 硬熔断） | 基于 24 次真实 Token Profile 的 **100 步成本模拟** | `artifacts/phase_d7/model_routing_ablation.json` | `8e0e044` | 否（用真实 Token 分布） | 是 | **C** | **谨慎可写**：必须明确标注“100 步 Token Profile 成本消融模拟估算”，严禁写“线上实测降本” |
| **M-12** | UE 5.9 实机 PIE 采样 | 稳态 **`59.57 FPS`**（含截图 I/O `55.68 FPS`）、`P95 17.42 ms`、峰值显存 **`1,008 MB`**、`REAL_RUNTIME_ERROR=0` | RTX 3060 6GB，`1600×903` PIE **12.75s（710 帧）短时采样** | `artifacts/phase_d5/ui_audit_report.json` | `8e0e044` | 否 | UE5 内可复跑 | **B** | **可写**：必须限定“短时 PIE 采样”，不称为商业压测 |
| **M-13** | 工程 Failure Cases 沉淀 | **`10` 起** (`FC-001..FC-010`) | 仓库真实事故复盘 | `failure_cases/cases.json` | `8e0e044` | — | 是 | **A** | **可写** |
| **M-14** | 外部真人试玩 (`HUMAN_PLAYTESTED`) | **`0` 份真实记录 (`NOT_VERIFIED`)**（另含 4 份 Synthetic 模拟记录） | `docs/playtest/playtest_sessions.json` | `docs/playtest/playtest_sessions.json` | `8e0e044` | — | — | **D** | **禁止写成已验证**：如被问及必须坦承为 `NOT_VERIFIED` |
| **M-15** | OpsPilot 测试现状 | **`328 passed`**（SQLite）+ **`14 skipped`**（PG 集成）+ **`3 skipped`**（在线 LLM） | `D:\Workspace\OpsPilot` Win11 Py 3.12 | `D:\Workspace\OpsPilot\README.md` | `c46ce52` | 否 | 是 | **B** | **可写**：必须写明“SQLite 单元测试”并诚实备注“14 项 PG 集成与 3 项在线 LLM 受控跳过” |
| **M-16** | GameBench `01_task_success_rate.value` | JSON 内为 `1.0`（指代 R1 反思后 + 32 确定性 `40/40`） | `gamebench_v1_report.json:51` | `artifacts/phase_d7/gamebench_v1_report.json` | `bfdd805` | 混合 | 是 | **C（易误解）** | **禁止在简历写 `40/40` 或 `100%`**：统一使用 M-02 与 M-05 分层数据 |
