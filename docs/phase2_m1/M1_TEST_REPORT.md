# M1 全量测试与回归验证报告 (`M1_TEST_REPORT.md`)

- **执行命令**：`python -m pytest tests/ -v`（工作目录 `D:\Workspace\AegisForge`）
- **退出码**：`0`
- **结果汇总**：**`220 passed in 93.73s (0:01:33)`**（`0 failed`, `0 skipped`, `0 xfailed`）
- **组成**：Phase 0/1/1.5 既有测试 `205` 项 + Phase 2 M1 新增测试 `15` 项 = `220` 项
- **状态**：`PASS`

---

## 1. 新增 4 套 M1 测试套件明细（全部严格隔离于 `tmp_path`）

| 测试文件 | 用例数 | 覆盖目标 | 结果 |
|---|---:|---|---|
| `tests/test_m1_canonical_schemas_and_compatibility.py` | 4 | 24 卡 / 5 波 10 妖魔 / 4 奇遇严格 Schema 无损 Round-Trip；`break_power`/`self_cost_hp`/`THORNS_12`/`TEMPER`/`FLOW_DRAW`/`KILL_MAXHP`/`SELF_BURN_3`/`SHIELD_SLAM` 保留；拒绝 `THORNS_6`/`TEMPER_NEXT`/危险键/`hp_cost`；基线 9 处漂移检出与 `rel_m1_copy_aligned_v1` 0 漂移 | `4 passed` |
| `tests/test_m1_single_source_of_truth.py` | 3 | `card_art_renderer`/`balance_auditor` 无硬编码且直连 `CanonicalGameDataLoader`；隔离 `tmp_path` 新发布无需改代码即刻生效；篡改 Active Release 触发 `CanonicalDataSourceError`（Fail-Closed） | `3 passed` |
| `tests/test_m1_release_snapshot_and_rollback.py` | 4 | `DRAFT→VALIDATED→APPROVED→PUBLISHED` 严格状态机与不可变 ID 保护；严格校验失败阻断审批；`pre_replace_hook` 模拟切指针崩溃保持旧指针且回退 manifest 为 `APPROVED`；排他锁 `ReleaseConflictError`、非破坏性回滚与历史快照 SHA-256 零变动、拒绝回滚至损坏/不存在/草稿快照 | `4 passed` |
| `tests/test_m1_paired_crn_and_statistics.py` | 4 | 手算精确校验 Wilson 95% CI（含 `p=0`/`p=1` 边界）与 `recommended_sample_size(0.05)==385`；手算校验 `t_critical_95`、`paired_difference_ci`、方差缩减比 `1/3` 与零方差保护；`SubstreamRNGFactory` 跨波次隔离与同种子比特级复现；配对 A/B CRN 对比与错种子拒绝及强制边界声明 | `4 passed` |

---

## 2. 历史全量回归验证

| 历史阶段测试范围 | 数量 | 结果 | 关键验证点 |
|---|---:|---|---|
| Phase 0 战斗核 / AIGC / UE5 配置 / 铜炉旧图 | 180 | `PASS` | `liaozhai_combat_kernel` 8/8、`balance_auditor` 3/3、`card_art_renderer` 3/3 全部无回归 |
| Phase 1 & 1.5 Copilot 编排、安全、并发、崩溃恢复与 14 项 ADV | 25 | `PASS` | `copilot/tools.py` 切入 `CanonicalGameDataLoader` 后 25/25 无回归 |
| Phase 2 M1 新增数据底座与统计回归 | 15 | `PASS` | 全覆盖 Schema / 真源 / 发布回滚 / CRN 统计 |
| **合计** | **220** | **`PASS`** | 退出码 `0`，零跳过、零放宽断言 |

---

## 3. 未执行与未验证范围（如实标注）

| 范围 | 状态 | 原因 |
|---|---|---|
| UE 5.9 PIE 实机联调 | `NOT_RUN` | M1 严格禁止修改 `ue5_rift_echoes/`，UE5 接入属于 M5 |
| `:8080` 线上 HTTP 服务热重载验证 | `NOT_RUN` | 旧 PID 14984 已随宿主机重启退出，且授权明确不操作线上服务 |
| 真实 LLM API 调用 | `NOT_RUN` | M1 不接真实 LLM |
| PostgreSQL 多主机分布式发布锁 | `DESIGNED_NOT_IMPLEMENTED` | M1 为单机本地 `O_CREAT \| O_EXCL` 文件锁 + NTFS `os.replace` |
| 真实人类玩家体验/留存测试 | `NOT_VERIFIED` | 仿真器仅为固定启发式 Bot，无法替代人工 Playtest |
