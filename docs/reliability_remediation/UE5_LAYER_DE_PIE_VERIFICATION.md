# UE 5.9 Layer D + Layer E（16:9 GUI PIE）隔离沙盒实机加载验证报告

- **执行脚本**：`scripts/verify_ue5_layer_de_pie.py` + `ue5_rift_echoes/Tools/ue5_layer_de_pie_driver.py`
- **原始证据 JSON**：`artifacts/phase_d9_unified_loop/ue5_layer_de_verification.json`
- **真实 16:9 PIE 截图**：`artifacts/phase_d9_unified_loop/ue5_layer_e_sandbox_release_pie.png`（`1600×902`）
- **UE 5.9 原始运行日志**：`artifacts/logs/phase_d9_ue5_layer_de_pie.log`

---

## 一、UE 5.9 六层真实性矩阵（v1.2.0-verified 升级终版）

| 层级 | 字段名 | 最终状态 | 实测证据 |
| :---: | :--- | :---: | :--- |
| **A** | `layer_a_python_read` | **`PASS`** | 外部 CPython 纯 stdlib `RuntimeContentRegistry` 读取隔离候选 Release |
| **B** | `layer_b_sha256_integrity` | **`PASS`** | 外部 Python 校验 `active_release.json` / `manifest.json` / `bundle_sha256` / `release_audit.jsonl` |
| **C** | `layer_c_ue5_python_plugin` | **`PASS`** | 真实 `UnrealEditor-Cmd.exe`（UE `5.9.0` / 内嵌 Python `3.13.17`，PID `6432`）进程内加载临时候选 Release |
| **D** | `layer_d_ue5_runtime_content` | **`PASS`** | 真实 `UnrealEditor.exe`（UE `5.9.0`）GUI PIE 运行时通过只读环境变量 `AEGISFORGE_RELEASES_ROOT` 加载隔离候选快照 `rel_cand_ue5_layerde_pie_v1`，打印 `[UE5_LAYER_D_CONTENT_VERIFIED] release_id=rel_cand_ue5_layerde_pie_v1 ... card=CARD_ClockShield old_val=7 new_val=8 ok=True` |
| **E** | `layer_e_gui_pie` | **`PASS`** | 进入 Wave 1 实机战斗画面（`1600×902` 真实 16:9），手牌实机渲染更新后的 `CARD_ClockShield`（护盾 `8`），抓拍 `ue5_layer_e_sandbox_release_pie.png`，程序化校验 `REAL_RUNTIME_ERROR == 0`、`LogScript: Error == 0`、`max_purple_void_ratio == 0.0` |
| **F** | `layer_f_packaged_build` | **`BLOCKED`** | UE 5.9 `PythonScriptPlugin` 为 `UncookedOnly`（仅限 Editor 目标）；独立 Win64 Shipping `.exe` 需迁移 C++ 插件，诚实标注 `BLOCKED` |

---

## 二、冻结资产零漂移核验

- `data/releases/active_release.json`：前后 SHA-256 均为 `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A`（零改动）
- `L_LanruoCourtyard_VS.umap`：前后 SHA-256 均为 `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E`（零改动）
- `L_RiftTable_Main.umap`：前后 SHA-256 均为 `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F`（零改动）
