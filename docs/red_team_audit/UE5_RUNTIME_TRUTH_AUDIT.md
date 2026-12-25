# UE5 集成真实性专项红队审计（UE5 Runtime Truth Audit）

> **核心审计目标**：彻底剥离“纯 Python 离线读取校验”与“真实 UE 5.9 引擎进程内运行”的界线，核查 `ue5_loader_verified=true` 的真实生成逻辑与调用方，杜绝任何隐性或显性的引擎验证冒充。

---

## 一、`RuntimeContentRegistry` 与 `ue5_loader_verified=true` 源码溯源

### 1.1 `ue5_loader_verified=true` 的精确生成位置
位于 `apps/forge_harness/unified_balance_loop.py:747-757`：
```python
# 7. Real UE 5.9 Pure-Stdlib RuntimeContentRegistry SHA-256 & Entity Verification
registry = RuntimeContentRegistry()
load_res = registry.load_active_release(releases_root=self.sandbox_releases_root)
result.candidate_release_id = cand_release_id
result.candidate_manifest_sha256 = pub_ptr.manifest_sha256
result.candidate_bundle_sha256 = pub_ptr.bundle_sha256
result.ue5_loader_verified = bool(
    load_res.ok
    and load_res.active_release_id == cand_release_id
    and load_res.manifest_sha256 == pub_ptr.manifest_sha256
)
```

### 1.2 实际运行进程与环境核验
- 运行 `scripts/run_unified_balance_loop.py` 与 `tests/test_95plus_unified_balance_loop.py` 时的实际宿主进程是 **外部 CPython 3.12 (`D:\Python1\python.exe`)**。
- 代码通过 `sys.path.insert(0, str(UE5_PY_ROOT))`（`unified_balance_loop.py:41`）直接导入了 `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` 中的纯 Python 标准库类 `RuntimeContentRegistry`。
- **全过程无 `UnrealEditor.exe` 进程、无 UE 5.9 内嵌 Python 3.13、无 `import unreal`、无关卡加载、无 PIE 视口渲染！**
- 检索全仓 `RuntimeContentRegistry` 全部调用者：
  - **外部 CPython 调用方**：`apps/forge_harness/unified_balance_loop.py`、`tests/test_95plus_unified_balance_loop.py`、`tests/test_m2_ue5_runtime_adapter.py`、`tests/test_phase3_playable_slice_eval_harness.py`、`tests/test_phase4b_*`、`tests/test_phase4c_*`。
  - **UE 5.9 编辑器脚本调用方（历史阶段，本轮未重跑）**：`ue5_rift_echoes/Tools/m2_ue59_runtime_verify.py:50`（以及 `rift_table_game.py` 运行时加载器）。

---

## 二、A–F 六层 UE5 集成真实性裁决矩阵

| 层级 | 验证定义 | 本轮 Phase D9 统一闭环状态 | 历史基线（Phase D5 / `8e0e044`）状态 | 精确证据与裁决说明 |
| :---: | :--- | :---: | :---: | :--- |
| **A 层** | Python 端读取 Release | **VERIFIED** | **VERIFIED** | `RuntimeContentRegistry.load_active_release()` 在 CPython 3.12 中真实读取 `sandbox_releases/active_release.json` 及 3 个实体 JSON（耗时 `19.89 ms`，24 张卡） |
| **B 层** | Python 端 SHA-256 与 Schema 校验 | **VERIFIED** | **VERIFIED** | `ManifestIntegrityVerifier` 真实校验了 `manifest_sha256`、`file_sha256`、`bundle_sha256`、Schema 版本与字段白名单（代码与 UE5 端共享同一纯 stdlib 模块） |
| **C 层** | UE5 `PythonScriptPlugin`（Py 3.13）实际调用 | **NOT_VERIFIED** | **VERIFIED**（历史资产/M2 脚本） | 本轮新发布的 `rel_cand_ubl_*` **从未在 `UnrealEditor.exe` 内嵌 Python 3.13 中加载过**；历史证据见 `artifacts/phase_d5/ue_asset_validation.json`（60/60 资产） |
| **D 层** | UE5 游戏运行时 (`RiftTableRuntime`) 实际加载 | **NOT_VERIFIED** | **VERIFIED**（历史 `phase15` 通道） | 本轮统一闭环候选快照未接入真实 UE5 `RiftTableRuntime`；历史 `phase15` 通道已由 `ui_audit_report.json` 实机加载 |
| **E 层** | GUI PIE 中实际运行并验证 | **NOT_VERIFIED** | **VERIFIED_WITH_LIMITATIONS**（历史 12.75s 短时采样 + MP4） | 本轮未启动 UE5 PIE 验证新候选包；历史证据见 `artifacts/phase_d5/ui_audit_report.json`（`1600×903`, `59.57 FPS`, `1,008 MB`）及 `demo_ue5_live_gameplay.mp4` |
| **F 层** | 打包后的独立游戏 (`.exe`) 实际运行 | **BLOCKED** | **BLOCKED** | UE 5.9 零 C++ 下 `PythonScriptPlugin` 与 `ModelContextProtocol` 属 `UncookedOnly`，无法打独立 Shipping `.exe`（`artifacts/phase_d4/packaging_audit.md`） |

---

## 三、红队硬性裁决

1. **严禁将 `ue5_loader_verified=true` 标注为 UE5 Runtime PASS**：该字段在本轮仅证明 **A + B 层（纯 Python 离线适配器契约与 SHA-256 校验通过）**，不证明真实 UE 5.9 引擎加载通过。
2. **命名与口径纠正建议（供下一轮授权修复，本轮不改源码）**：
   - 源码字段 `ue5_loader_verified` 应更名为 `release_adapter_verified`（并额外记录 `executed_inside_ue5: false`），彻底杜绝阅读者误以为启动了 UE5 进程。
   - 简历与汇报中必须拆开写：**“在统一闭环中经纯 stdlib Release 适配器（与 UE 5.9 端同源）完成离线 SHA-256/Schema 加载校验”**，与历史 **“在 UE 5.9 编辑器 PIE 实机加载验证（1600×903 短时采样与录屏）”** 严格区分，绝不混为一谈。
