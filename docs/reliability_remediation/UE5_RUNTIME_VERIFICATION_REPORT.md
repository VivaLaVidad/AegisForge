# UE5 六层验证真实性报告（RT-02 — UE5 Runtime Verification）

- **验证日期（UTC）**：`2026-12-25`
- **工作分支**：`feat/95plus-unified-balance-loop`
- **核心结论**：**`VERIFIED_WITH_LIMITATIONS`**（Layer A / B / **Layer C 真实 `UnrealEditor-Cmd.exe` UE 5.9 进程内加载**均实测 **`PASS`**；Layer D / E / F 诚实标注 **`NOT_RUN`**，绝不以 C 层冒充 D/E/F）

---

## 一、六层验证矩阵（A–F 逐层实证）

| 层级 | 字段名 | 本轮状态 | 实际执行证据与边界说明 |
| :---: | :--- | :---: | :--- |
| **A** | `layer_a_python_read` | **`PASS`** | 外部 CPython 3.12 通过纯 stdlib `RuntimeContentRegistry().load_active_release()` 读取隔离候选 Release（`P6-01`, `P6-02`）。 |
| **B** | `layer_b_sha256_integrity` | **`PASS`** | 外部 Python 校验 `active_release.json`、`manifest.json` SHA-256、实体文件重算 `bundle_sha256` 与 `release_audit.jsonl`（`P6-01`, `P6-02`）。 |
| **C** | `layer_c_ue5_python_plugin` | **`PASS`** | **真实 UE 5.9 无头进程实测通过**：`scripts/verify_ue5_release_runtime.py` 启动真实 `D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe`（PID `6432`，耗时 `18.75s`，退出码 `0`），在其内嵌 Python `3.13.17` 环境中成功 `import unreal`（引擎版本 `5.9.0-61469031+++UE5+Release-5.9`），调用 `RuntimeContentRegistry().load_active_release()` 加载临时候选快照 `rel_cand_ue5_layerc_probe_v1`（24 张卡牌、`bundle_sha256 = 3506d44e27d3d13e6e92410f6e8cf1bd961158343a40c30704ecffe34b00693a`、补丁验证字段 `CARD_ClockShield.shield = 8`），且正式 `data/releases/active_release.json` SHA-256 前后严格零变化。原始证据：`artifacts/phase_d9_unified_loop/ue5_process_verification.json` 与 `artifacts/logs/phase6_ue5_process_verify.log`。 |
| **D** | `layer_d_ue5_runtime_content` | **`NOT_RUN`** | C 层证明了 UE 5.9 嵌入式 Python 能通过适配器加载并解析候选实体对象（`RuntimeCardEntity`），但本轮未在真实游戏关卡运行时上下文中实例化对局验证数值生效，故严格标记 `NOT_RUN`。 |
| **E** | `layer_e_gui_pie` | **`NOT_RUN`** | 本轮未启动图形界面 GUI PIE 实机试玩（历史 Phase D5 曾记录 `1600×903` 59.57 FPS 截图与遥测，仅作为历史档案单列，不冒充本轮 E 层实测）。 |
| **F** | `layer_f_packaged_build` | **`NOT_RUN`** | 本轮未执行 `RunUAT BuildCookRun` 独立打包构建。核查 `RiftEchoes.uproject`：`AegisForgeTools` 插件配置为 `TargetAllowList: ["Editor"]`，说明该编辑器工具插件仅面向 Editor 目标；但项目本身存在 `scripts/package_win64_demo.ps1` 与 `packaging_audit.md`，因本轮未实际执行构建与启动测试，故如实记为 `NOT_RUN`（非武断声称绝对不可打包，也绝不声称已通过）。 |

---

## 二、离线模式语义约束实证

- `BalanceLoopResult` 与 `scripts/run_unified_balance_loop.py` 已废弃笼统的布尔声明，新增 `ue5_verification_layers`、`release_adapter_verified`、`executed_inside_ue5`、`ue5_editor_process_verified`。
- 离线 CPython 运行时强制：`executed_inside_ue5 = False`、`ue5_editor_process_verified = False`、C–F 全部为 `NOT_RUN`（`P6-01`, `P6-02` 通过）。
- 独立校验器 `validate_ue5_verification_receipt()` 对缺失 `unreal`、错误引擎版本、适配器失败等伪造回执 100% 拒绝（`P6-03` 通过）。
