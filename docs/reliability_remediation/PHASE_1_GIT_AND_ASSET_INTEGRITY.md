# Phase 1 Git 变更与受保护资产完整性核验报告

- **核验时间**：2026-12-25 10:09 (UTC+8)
- **分支与 HEAD**：`feat/95plus-unified-balance-loop` @ `8e0e0442e28725773ae5ec563b5f4191e8b22caf`（未 commit、未 merge、未 push）

---

## 一、冻结资产与历史副产物前后 SHA-256 逐项比对（100% 零漂移）

| 文件路径 | Phase 0 基线 SHA-256 | Phase 1 结束后 SHA-256 | 结果 |
| :--- | :--- | :--- | :---: |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_LanruoCourtyard_VS.umap` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | `576E57E18CCE6BA05672DBB6A31BAA669BC9883092ABFADB48B057BC8905760E` | **IDENTICAL** |
| `ue5_rift_echoes/Content/RiftTable/Maps/L_RiftTable_Main.umap` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | `8A9F9EB12F493A6E77401829DAD716BDDF74C67FC8D321773CD9DE5AA7FFDF4F` | **IDENTICAL** |
| `apps/liaozhai_combat_kernel/resolver.py` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` | `19E0B3946195A19E30D6C6BEC6307F7638FE86ED757A4877924DCAB248709A2A` | **IDENTICAL** |
| `apps/liaozhai_combat_kernel/sword_forge.py` | `E1C13D9D01D14C75AD18E5570022BD5E50C8618BF2C678D6EBF18D6ED75AD0DB` | `E1C13D9D01D14C75AD18E5570022BD5E50C8618BF2C678D6EBF18D6ED75AD0DB` | **IDENTICAL** |
| `data/releases/active_release.json` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A` | `037A0FCA6EBD850622084154F24D51D456F59BACCD63673062497D4AC19DF65A` | **IDENTICAL** |
| `artifacts/phase14/visual_baseline/visual_baseline_sha256_manifest.json` | `4D6AB7A053A8E0970539886DD12BB8F0C359C40955B84CC08B9C12BBBDDD5F17` | `4D6AB7A053A8E0970539886DD12BB8F0C359C40955B84CC08B9C12BBBDDD5F17` | **IDENTICAL** |
| `apps/forge_backend/game_data/release/release_manager.py` | `F339497E76B255B14AF0B1BF8AC69BD7B8838A54DDDF640AA1A78E38A66AFAEA` | `F339497E76B255B14AF0B1BF8AC69BD7B8838A54DDDF640AA1A78E38A66AFAEA` | **IDENTICAL** |
| `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` | `CC21E948B8C55A20FB2C7CD896B60C969D2D1161AEE17B9C92B8677DFE529EA0` | `CC21E948B8C55A20FB2C7CD896B60C969D2D1161AEE17B9C92B8677DFE529EA0` | **IDENTICAL** |
| `artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json`（留待 Phase 8） | `C78472B6F897101AB4E83F79A9E7128B12E3EC41336EF5781F0B3CD93C48630B` | `C78472B6F897101AB4E83F79A9E7128B12E3EC41336EF5781F0B3CD93C48630B` | **未再被污染** |
| `artifacts/phase15/content_agent_ledger.json`（留待 Phase 8） | `91CFC68E2D21CEC4703BEECB97A3B504A36D9EFCAAEF468B3D877BAB0970BB31` | `91CFC68E2D21CEC4703BEECB97A3B504A36D9EFCAAEF468B3D877BAB0970BB31` | **未再被污染** |
| `artifacts/phase_d7/repo_release_audit.json`（留待 Phase 8） | `F432259A54C726FBBC35089AE29748E2CADD856A7A31980A461C81E5527FA2DA` | `F432259A54C726FBBC35089AE29748E2CADD856A7A31980A461C81E5527FA2DA` | **未再被污染** |
| `artifacts/phase_d7/repo_release_audit.md`（留待 Phase 8） | `3495B3E9D46471643856CF71C2B4B59F1C579164559EE334A14D948FD3231445` | `3495B3E9D46471643856CF71C2B4B59F1C579164559EE334A14D948FD3231445` | **未再被污染** |

---

## 二、Git Diff 统计快照（相对 `8e0e044`）

```text
 apps/forge_harness/__init__.py                                     |  53 ++-
 apps/forge_harness/hitl_gates.py                                   | 411 +++++++++++++++++++--
 apps/forge_harness/isolation.py                                    | 116 +++++-   (Phase 0 基线原有，Phase 1 未触碰)
 artifacts/phase14/visual_baseline/visual_regression_gate_last_run.json | 2 +-   (Phase 0 基线原有，Phase 1 未触碰)
 artifacts/phase15/content_agent_ledger.json                        |   2 +-     (Phase 0 基线原有，Phase 1 未触碰)
 artifacts/phase_d7/repo_release_audit.json                         |   6 +-     (Phase 0 基线原有，Phase 1 未触碰)
 artifacts/phase_d7/repo_release_audit.md                           |   2 +-     (Phase 0 基线原有，Phase 1 未触碰)
 7 files changed, 535 insertions(+), 57 deletions(-)
```

未跟踪新增（严格在 Phase 1 白名单与文档目录内）：
- `apps/forge_harness/state_store.py`
- `apps/forge_harness/unified_balance_loop.py`（更新）
- `scripts/run_unified_balance_loop.py`（更新）
- `tests/test_95plus_unified_balance_loop.py`（仅加强 `test_95p_07`）
- `tests/test_reliability_remediation_p0_p1.py`
- `artifacts/logs/phase1_red_phase_before_fix.log`、`artifacts/logs/phase1_green_targeted_tests.log`
- `docs/reliability_remediation/PHASE_1_*.md`（6 份验收报告）
