# M1 发布流水线与回滚实证验证报告 (`M1_RELEASE_VALIDATION_REPORT.md`)

- **测试套件**：`tests/test_m1_release_snapshot_and_rollback.py`（4 项测试全部 `PASS`）+ 真实 `data/releases/` 双快照实机发布
- **状态**：`PASS`

---

## 1. 仓库真实已发布快照清单 (`data/releases/`)

| `release_id` | `content_version` | `parent_release_id` | `validation_status` | `copy_drift_count` | `release_status` | `bundle_sha256`（前 16 位） |
|---|---|---|---|---:|---|---|
| `rel_m1_baseline_v0` | `1.0.0-baseline` | `null` | `PASSED`（非严格文案模式） | `9` | `PUBLISHED` | `daefc4e86041dd75` |
| `rel_m1_copy_aligned_v1` | `1.0.1-copy-aligned` | `rel_m1_baseline_v0` | `PASSED`（`strict_copy_as_blocker=True`） | `0` | `PUBLISHED`（**当前 Active**） | `3e6fb492dfe528df` |

当前 `data/releases/active_release.json` 指针校验：
- `active_release_id`: `rel_m1_copy_aligned_v1`
- `previous_release_id`: `rel_m1_baseline_v0`
- `manifest_sha256`: `8f58cb6b181531e1edb2856ad77c6f36ffbdd1c4860d540c9504093460a91bc9`
- `switch_type`: `PUBLISH`

---

## 2. 故障与边界场景验证矩阵（隔离 `tmp_path` 实测）

| 验证场景 | 对应测试函数 | 预期行为 | 实测结果 | 状态 |
|---|---|---|---|---|
| 正常全流程 `DRAFT → VALIDATED → APPROVED → PUBLISHED` | `test_m1_release_state_machine_enforces_draft_validated_approved_published` | 每步落盘审计且最终切换 Active Pointer | 通过，指针 `switch_type=PUBLISH` | `PASS` |
| 重复创建相同 `release_id` | 同上 | 抛出 `ReleaseAlreadyExistsError`，历史快照不可变 | 抛出 `ReleaseAlreadyExistsError` | `PASS` |
| 跳步审批/发布（`DRAFT→APPROVED/PUBLISHED`、`VALIDATED→PUBLISHED`） | 同上 | 抛出 `ReleaseStateError` | 全部拦截 | `PASS` |
| 校验失败（含未对齐文案且开启 `strict_copy_as_blocker=True`） | `test_m1_failed_validation_blocks_approval_and_publish` | `validation_status=FAILED`，阻止进入 `APPROVED` | 拦截 `approve_release` | `PASS` |
| 切换中途磁盘失败（`pre_replace_hook` 在 `os.replace` 前抛 `OSError`） | `test_m1_mid_switch_failure_preserves_previous_active_pointer_and_reverts_manifest` | 旧指针保持 `rel_v1`、零残留 `.tmp`、`rel_v2` manifest 回退 `APPROVED` 且重试成功 | 全部断言通过 | `PASS` |
| 并发切换排他锁竞争 | `test_m1_concurrent_publish_lock_conflict_and_non_destructive_rollback` | 持有锁时另一回滚抛出 `ReleaseConflictError` | 抛出 `ReleaseConflictError` | `PASS` |
| 非破坏性回滚 + 历史快照 SHA-256 校验 | 同上 | 指针退回 `rel_v1` (`switch_type=ROLLBACK`)，`rel_v1`/`rel_v2` 原文件 SHA-256 零变动 | 字节级 SHA-256 完全一致 | `PASS` |
| 拒绝回滚到不存在/未发布/被篡改快照 | 同上 | 分别抛出 `ReleaseNotFoundError`、`ReleaseStateError`、`CorruptedReleaseError`，当前指针不受影响 | 全部拦截且 `rel_v1` 保持 Active | `PASS` |
| Active Release 落盘文件被篡改 | `test_m1_loader_fails_closed_on_corrupted_active_release_instead_of_silent_fallback` | `CanonicalGameDataLoader.load_bundle()` 抛出 `CanonicalDataSourceError` | Fail-Closed 拦截 | `PASS` |
