# M2 分层测试与故障回归报告 (`M2_TEST_REPORT.md`)

- **全量回归命令**：`python -m pytest tests/ -v`（工作目录 `D:\Workspace\AegisForge`）
- **退出码**：`0`
- **结果汇总**：**`226 passed in 95.80s (0:01:35)`**（`0 failed`, `0 skipped`, `0 xfailed`）
- **组成**：既有 `220` 项（Phase 0/1/1.5/M1）+ 新增 `6` 项 M2 专项测试（`tests/test_m2_ue5_runtime_adapter.py`，独立运行 `0.48s` 全通过）
- **状态**：`PASS`

---

## 1. M2 新增分层测试覆盖矩阵

| 测试函数 | 测试层次 | 覆盖场景 | 结果 |
|---|---|---|---|
| `test_m2_adapter_has_zero_backend_dependencies_and_zero_hardcoded_dev_paths` | 静态架构 / AST | AST 校验 `runtime_release_adapter.py` 零 `apps`/`pydantic`/`fastapi`/`sqlalchemy`/`unreal` 依赖；适配器与 `rift_table_game.py` 均零 `D:\Workspace` 硬编码路径 | `PASS` |
| `test_m2_release_locator_priority_di_env_ini_and_relative` | 单元测试 | 验证 `explicit_arg > env:AEGISFORGE_RELEASES_ROOT > ue_ini:DefaultGame.ini` 定位优先级与 `VerticalSliceCardId=CARD_EmberSlash` | `PASS` |
| `test_m2_real_active_release_loads_losslessly_and_maps_vertical_slice_card` | 集成测试 | 读取真实 `data/releases/` (`rel_m1_copy_aligned_v1`)，验证 24 卡 / 5 波 / 4 奇遇、`CARD_EmberSlash` 含 `×1.65`、保留 `break_power`/`self_cost_hp`/`THORNS_12`、与后端 M1 `CanonicalGameDataLoader` 100% 字典一致 | `PASS` |
| `test_m2_fault_1_to_6_pointer_manifest_file_hash_missing_and_schema` | 故障测试 1–6 | 缺失 Pointer (`RELEASE_NOT_FOUND`)、篡改 Manifest (`MANIFEST_HASH_MISMATCH`)、篡改 `card_catalog.json` (`FILE_HASH_MISMATCH`)、缺失实体文件 (`RELEASE_NOT_FOUND`)、缺失快照目录 (`RELEASE_NOT_FOUND`)、不支持 Schema (`UNSUPPORTED_SCHEMA_VERSION`) | `PASS` |
| `test_m2_fault_7_to_10_duplicate_unknown_effect_corrupt_json_and_lkg_preservation` | 故障测试 7–10 | 重复 `card_id` (`DUPLICATE_ENTITY_ID`)、未知效果 `THORNS_6` (`INVALID_ENTITY_DATA`)、误名 `hp_cost` (`INVALID_ENTITY_DATA`)、截断 JSON (`INVALID_POINTER`)、空卡池 (`EMPTY_RELEASE`)，且全程验证 Last-Known-Good 快照零受损 | `PASS` |
| `test_m2_vertical_slice_card_gameplay_execution_matches_backend_kernel_100_percent` | 玩法一致性测试 | 将 UE5 Adapter 加载的 `CARD_EmberSlash` 传入共享 `resolve_card_on_target`，对 Wave-1 `阴司纸人童`（弱点火）与 `WOOD` 印目标（相生×1.65）结算，断言与后端加载结果 100% 相等 | `PASS` |

---

## 2. UE 5.9 专项与既有测试零回归核验

- `tests/test_ue59_project_and_mcp_bridge.py`：9/9 `PASS`（Zero-Compiler `RiftEchoes.uproject`、`DefaultEngine.ini`、`DefaultRemoteControl.ini` 全部零回归）；
- `tests/test_m1_*.py`：15/15 `PASS`；
- Phase 0 / Phase 1 / Phase 1.5：205/205 `PASS`。
