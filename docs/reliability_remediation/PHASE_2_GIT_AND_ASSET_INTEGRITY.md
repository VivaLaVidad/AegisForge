# Phase 2 Git 状态、修改白名单与资产完整性核验报告

- **当前分支**：`feat/95plus-unified-balance-loop`
- **当前 HEAD**：`8e0e0442e28725773ae5ec563b5f4191e8b22caf`（与 Phase 0 / Phase 1 完全一致，未执行 `git commit / merge / push / reset / clean`）
- **后台进程核验**：`UnrealEditor*`、`uvicorn`、`pytest` 残留进程数 = **`0`**

---

## 一、`git status --short` 与 `git diff --stat`

```text
 M apps/forge_harness/__init__.py
 M apps/forge_harness/hitl_gates.py
 M apps/forge_harness/isolation.py
 M apps/forge_harness/model_router.py
 M artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json
 M artifacts/phase15/content_agent_ledger.json
 M artifacts/phase_d7/repo_release_audit.json
 M artifacts/phase_d7/repo_release_audit.md
?? apps/forge_harness/state_store.py
?? apps/forge_harness/unified_balance_loop.py
?? artifacts/phase_d9_unified_loop/
?? docs/red_team_audit/
?? docs/reliability_remediation/
?? docs/upgrade_95plus/
?? scripts/run_unified_balance_loop.py
?? tests/test_95plus_unified_balance_loop.py
?? tests/test_phase2_budget_governance.py
?? tests/test_reliability_remediation_p0_p1.py
```

```text
 apps/forge_harness/__init__.py                     |  65 +++-
 apps/forge_harness/hitl_gates.py                   | 411 +++++++++++++++++++--
 apps/forge_harness/isolation.py                    | 116 +++++-
 apps/forge_harness/model_router.py                 | 143 ++++++-
 .../visual_regression_gate_last_run.json           |   2 +-
 artifacts/phase15/content_agent_ledger.json        |   2 +-
 artifacts/phase_d7/repo_release_audit.json         |   6 +-
 artifacts/phase_d7/repo_release_audit.md           |   2 +-
 8 files changed, 684 insertions(+), 63 deletions(-)
```

*(注：`hitl_gates.py` 为 Phase 1 修改、`isolation.py` 与 4 个 `artifacts/` 时间戳文件为 Phase 0 之前既有工作区改动，本轮 Phase 2 均未触碰。)*

---

## 二、Phase 2 白名单合规核验

| 文件路径 | Phase 2 授权状态 | 实际状态 |
| :--- | :---: | :--- |
| `apps/forge_harness/state_store.py` | 允许修改 | 已修改（新增预算账本与 C-03/C-05 修复） |
| `apps/forge_harness/model_router.py` | 允许修改 | 已修改（接入 SQLite 权威预算账本） |
| `apps/forge_harness/unified_balance_loop.py` | 允许修改 | 已修改（预留前移、错误分级、C-01/C-05 修复） |
| `apps/forge_harness/__init__.py` | 允许修改 | 已修改（导出 Phase 2 符号） |
| `tests/test_phase2_budget_governance.py` | 允许新增 | 已新增（14 项 Phase 2 专项测试） |
| `docs/reliability_remediation/PHASE_2_*.md` & `BUDGET_GOVERNANCE_REPORT.md` | 允许新增 | 已新增（5 份 Phase 2 报告，未覆盖 Phase 0/1 报告） |
| `tests/test_95plus_unified_balance_loop.py` | 允许必要兼容 | 未改动（原封不动 11/11 通过） |

---

## 三、全部 13 项受保护资产与历史文件 SHA-256 前后零漂移核验

| 文件路径 | Phase 1 结束 / Phase 2 开工前 SHA-256 | Phase 2 完成后 SHA-256 | 结论 |
| :--- | :--- | :--- | :---: |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | **一致** |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | **一致** |
| `apps/liaozhai_combat_kernel/resolver.py` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` | **一致** |
| `apps/liaozhai_combat_kernel/sword_forge.py` | `E1C13D9D01D14C75AD18E5570022BD5E50C8618BF2C678D6EBF18D6ED75AD0DB` | `E1C13D9D01D14C75AD18E5570022BD5E50C8618BF2C678D6EBF18D6ED75AD0DB` | **一致** |
| `data/releases/active_release.json` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A` | **一致** |
| `artifacts/phase14/visual_baseline/visual_baseline_sha256_manifest.json` | `4D6AB7A053A8E0970539886DD12BB8F0C359C40955B84CC08B9C12BBBDDD5F17` | `4D6AB7A053A8E0970539886DD12BB8F0C359C40955B84CC08B9C12BBBDDD5F17` | **一致** |
| `apps/forge_backend/game_data/release/release_manager.py` | `F339497E76B255B14AF0B1BF8AC69BD7B8838A54DDDF640AA1A78E38A66AFAEA` | `F339497E76B255B14AF0B1BF8AC69BD7B8838A54DDDF640AA1A78E38A66AFAEA` | **一致** |
| `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` | `CC21E948B8C55A20FB2C7CD896B60C969D2D1161AEE17B9C92B8677DFE529EA0` | `CC21E948B8C55A20FB2C7CD896B60C969D2D1161AEE17B9C92B8677DFE529EA0` | **一致** |
| `apps/forge_harness/isolation.py` | `BD08BE34A621BC37C8A9DB7C26303046BF1D95A2E682B0D492B48E3E0C53BD02` | `BD08BE34A621BC37C8A9DB7C26303046BF1D95A2E682B0D492B48E3E0C53BD02` | **一致** |
| `artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json` | `C78472B6F897101AB4E83F79A9E7128B12E3EC41336EF5781F0B3CD93C48630B` | `C78472B6F897101AB4E83F79A9E7128B12E3EC41336EF5781F0B3CD93C48630B` | **一致** |
| `artifacts/phase15/content_agent_ledger.json` | `91CFC68E2D21CEC4703BEECB97A3B504A36D9EFCAAEF468B3D877BAB0970BB31` | `91CFC68E2D21CEC4703BEECB97A3B504A36D9EFCAAEF468B3D877BAB0970BB31` | **一致** |
| `artifacts/phase_d7/repo_release_audit.json` | `F432259A54C726FBBC35089AE29748E2CADD856A7A31980A461C81E5527FA2DA` | `F432259A54C726FBBC35089AE29748E2CADD856A7A31980A461C81E5527FA2DA` | **一致** |
| `artifacts/phase_d7/repo_release_audit.md` | `3495B3E9D46471643856CF71C2B4B59F1C579164559EE334A14D948FD3231445` | `3495B3E9D46471643856CF71C2B4B59F1C579164559EE334A14D948FD3231445` | **一致** |
