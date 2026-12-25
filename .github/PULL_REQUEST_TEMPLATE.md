## Summary
- **Subsystem / Layer**: `forge_harness` | `liaozhai_combat_kernel` | `roguelike_sim_core` | `ue5_rift_echoes` | `evals`
- **Related Failure Case / Issue**: (e.g., `FC-006`, `SEC-05`)

## Deterministic Quality & Safety Checklist
- [ ] **Full Regression Suite**: `python -m pytest tests/ -q --tb=short` passes `455/455` locally & in GitHub Actions Windows CI.
- [ ] **Zero Frozen Binary Mutation (`SEC-04`)**: No unintended modifications to frozen `.umap` files or `data/releases/active_release.json` without `GATE_3_RELEASE_PUBLISH`.
- [ ] **Paired CRN Balance Non-Regression**: If combat or card numbers changed, ran `160` positive + `48` negative Paired CRN gates with `0` infinite-loop/overflow verdicts.
- [ ] **Security & Portability Hygiene (`SEC-01`, `SEC-06`)**: `0` plaintext API keys, `0` `.env` commits, and `0` hardcoded local drive paths (`Path(__file__).resolve()` used everywhere).
