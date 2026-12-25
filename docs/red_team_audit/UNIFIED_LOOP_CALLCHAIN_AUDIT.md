# 统一闭环调用链逐函数反向审计（Unified Loop Call-Chain Audit）

> **审计对象**：`scripts/run_unified_balance_loop.py` → `apps/forge_harness/unified_balance_loop.py` → `isolation.py` / `hitl_gates.py` / `model_router.py` / `security_guard.py` / `phase14_balance_agent.py` (`BalancePatchValidator`) / `release_manager.py` (`ContentReleaseManager`) / `runtime_release_adapter.py` (`RuntimeContentRegistry`) / `resolver.py`

---

## 一、从 CLI 入口开始的完整真实调用链

```text
scripts/run_unified_balance_loop.py:main() (L32-90)
  ├─ [L46-50] 实例化 Provider：默认 FakeDeterministicBalanceProvider()；仅当 --provider real_llm 时实例化 OpenAICompatibleBalanceProvider()
  ├─ [L51]    实例化 UnifiedBalanceClosedLoop(work_dir=out_dir, provider=provider)
  │            └─ unified_balance_loop.py:__init__() (L349-374)
  │                ├─ 初始化 ThreeTierModelRouter, SecurityGuard, HITLGateController
  │                └─ _ensure_sandbox_baseline() (L376-393) -> ContentReleaseManager(sandbox_releases_root) 种入 rel_sandbox_baseline_v0
  ├─ [L63]    loop.execute(req, approval_callback=_approve)
  │            └─ unified_balance_loop.py:execute() (L417-777)
  │                ├─ [L431]      _load_idempotency().get(req.request_id)       [!] 在 FileLockGuard 之前执行（TOCTOU 竞态）
  │                ├─ [L449-456]  with FileLockGuard(self.lock_path, ...)       -> isolation.py:acquire() (L133-171)
  │                ├─ [L462-465]  ReadBeforeWriteSnapshot.capture_before_write() [!] 仅采样 3 个基线文件，后续未调 write_text_checked
  │                ├─ [L499-620]  for attempt in range(1, max_attempts+1):
  │                │    ├─ [L501-521] router.route(...)                        -> model_router.py:route()
  │                │    ├─ [L525]     self.provider.generate(messages, attempt) [!] 先调用模型，尚未做预算拦截
  │                │    ├─ [L542]     self.security.check_output_for_secrets() -> security_guard.py:check_output_for_secrets()
  │                │    ├─ [L555]     self.router.authorize_and_record(...)    [!] 调用后才检查 $0.50 熔断
  │                │    ├─ [L570]     _extract_json_object(raw_text)           -> phase14_balance_agent.py:513
  │                │    └─ [L598]     validator.validate(prop)                 -> phase14_balance_agent.py:BalancePatchValidator.validate()
  │                │                  失败则追加 Reflexion 反馈到 messages 并 continue
  │                ├─ [L645-650]  CanonicalGameDataBundle.model_validate(...)
  │                ├─ [L652-653]  run_paired_crn_kernel_eval(base vs cand)     -> resolver.py:resolve_card_on_target + apply_damage_to_enemy & sword_forge.py
  │                ├─ [L668-698]  HITL 循环 (GATE_2_BRANCH_MERGE, GATE_3_RELEASE_PUBLISH):
  │                │    ├─ [L669]     hitl.request_gate(...)                   [!] 无条件覆写已有 UNKNOWN_PENDING_RECONCILIATION
  │                │    ├─ [L676-686] approval_callback -> approve() / reject_for_rework()
  │                │    └─ [L689]     hitl.require_approved(...)
  │                ├─ [L701]      hitl.mark_execution_started(...)             [!] status 仍保持 APPROVED，仅改 execution_status="IN_PROGRESS"
  │                ├─ [L715-737]  ContentReleaseManager: create_draft -> validate -> approve -> publish_release (沙盒目录)
  │                ├─ [L748-757]  RuntimeContentRegistry().load_active_release(releases_root=self.sandbox_releases_root) [!] 纯 CPython 进程执行
  │                ├─ [L768]      hitl.mark_execution_completed(...)
  │                └─ [L775-776]  _write_trace(result) [!] 序列化时 trace_path 仍为 null; _save_idempotency() [!] 非原子 write_text
  └─ [L66]    若传入 --verify-rollback -> loop.rollback_to_baseline() (L779-794)
               ├─ ContentReleaseManager.rollback_to_release("rel_sandbox_baseline_v0")
               └─ RuntimeContentRegistry().load_active_release(releases_root=self.sandbox_releases_root)
```

---

## 二、14 项核心审计问题逐条裁决

| # | 审计问题 | 裁决 | 精确源码位置与红队核实依据 |
| :---: | :--- | :---: | :--- |
| 1 | 请求是否真正进入统一 Harness？ | **VERIFIED_WITH_LIMITATIONS** | `run_unified_balance_loop.py:63` → `unified_balance_loop.py:417` 确实进入单一 `execute()`，串联了锁、路由器、安全扫描、校验器、CRN、HITL 与发布器；但 `WorktreeTransaction` 未被调用，且历史脚本（如 `phase14_balance_agent.py` 主入口）未切换至该入口。 |
| 2 | 是否使用真实 `request_id` 幂等控制？ | **VERIFIED_WITH_LIMITATIONS** | `unified_balance_loop.py:431-436` 确实读取持久化 `idempotency_ledger.json` 并在重复提交时返回 `IDEMPOTENT_REPLAY`（`test_95p_05` 验证 `provider.call_count == 1`）。**缺陷**：检查发生在获取 `FileLockGuard`（L449）之前存在 TOCTOU 并发竞态；`_save_idempotency`（L401）非原子写盘；失败结果（L533/549/566/626）也会永久缓存阻断重试。 |
| 3 | 是否真正建立隔离执行环境？ | **VERIFIED_WITH_LIMITATIONS** | 确实通过 `self.sandbox_releases_root = self.work_dir / "sandbox_releases"`（L359）与 `tempfile.TemporaryDirectory`（L716）实现了与正式 `data/releases/` 的目录隔离，保证 `active_release.json` 零修改。**局限**：未使用 `WorktreeTransaction` 建立 Git Worktree 隔离。 |
| 4 | Read-before-Write 是否在所有写入路径生效？ | **FAILED** | 仅在 `unified_balance_loop.py:462-465` 对 3 个基线文件调用了 `capture_before_write()`，**全程从未调用 `assert_ready_for_write()` 或 `write_text_checked()`**；对 `idempotency_ledger.json`、`hitl_checkpoint.json`、`traces/*.json` 与沙盒快照的写入均未经过 `ReadBeforeWriteSnapshot` 校验。 |
| 5 | 模型 Provider 是否真正执行？ | **VERIFIED_WITH_LIMITATIONS** | `unified_balance_loop.py:525` 确实调用了 `self.provider.generate(messages, attempt)`；但本次 CLI 实跑与全部 11 项单测运行的均是 `FakeDeterministicBalanceProvider`（`provider_mode="fake_deterministic"`），`OpenAICompatibleBalanceProvider` 本轮未被调用。 |
| 6 | `fake_deterministic` 和 `real_llm` 是否严格隔离？ | **VERIFIED** | 代码层面接口 `BalanceLLMProvider`（L72-79）强制声明 `provider_mode` 属性：`FakeDeterministicBalanceProvider.provider_mode = "fake_deterministic"`（L85），`OpenAICompatibleBalanceProvider.provider_mode = "real_llm"`（L137），且结果 JSON 与 Trace 均如实落盘 `provider_mode`，CLI 需显式传 `--provider real_llm` 才切云端。 |
| 7 | 预算是否在调用前检查？ | **FAILED** | **明确否决**：`unified_balance_loop.py:525` 先调用 `self.provider.generate(...)`，直到第 **555 行**才调用 `self.router.authorize_and_record(...)`。若调用真实收费云端 API，超预算当次请求已经发出并扣费后才会被熔断。 |
| 8 | Guardrail 是否能阻止非法 Patch？ | **VERIFIED** | `unified_balance_loop.py:598` 真实调用 `phase14_balance_agent.py:BalancePatchValidator.validate()`（覆盖证据缺失、不存在实体/参数、越界、0 费抽牌回能无限循环、核心卡单步 >45% 削弱及 Tier-2 战力漂移与帕累托支配），被拒补丁无法进入 L630 后的应用、CRN 与发布流程（`test_95p_04` 实证拦截 `REJECTED_INFINITE_LOOP_RISK` 与 `REJECTED_OUT_OF_RANGE`）。 |
| 9 | Reflexion 是否真正读取前一次失败反馈？ | **VERIFIED_WITH_LIMITATIONS** | `unified_balance_loop.py:576-577` 与 `615-619` 确实将上一轮 `raw_text` 与 `[Reflexion] <code/detail>` 追加到 `messages` 传入下一轮 `self.provider.generate(messages, attempt)`；但在离线测试 `test_95p_03` 中，`FakeDeterministicBalanceProvider` 按脚本索引返回预设字符串，并未真正解析 `messages` 内容（真实 LLM 消费 Reflexion 反馈仅见于历史 `phase14_balance_agent.py` + `qwen3.7-plus` Trace）。 |
| 10 | CRN 是否调用真实共享 `resolver.py`？ | **VERIFIED_WITH_LIMITATIONS** | `unified_balance_loop.py:61-62, 240-264` 确实 import 并调用真实 `apps/liaozhai_combat_kernel/resolver.py`（`resolve_card_on_target`、`apply_damage_to_enemy`）与 `sword_forge.py`（`SwordForgeState`）。**局限**：内置 `run_paired_crn_kernel_eval()` 是简化 2 波随机抽牌循环，实跑 CLI 产物中 `crn_before` 与 `crn_after` 胜率均为 `0.0`（`avg_turns: 7.08→7.12`），远不如 `phase_d5_balance_telemetry.py` 的 10 层 8 策略全流程仿真。 |
| 11 | HITL 拒绝是否能阻止后续发布？ | **VERIFIED** | `unified_balance_loop.py:679-687` 收到 `"REJECT"` 后调用 `hitl.reject_for_rework()`，置 `status="REJECTED_HITL"` 并直接 `return result`，跳过 L700+ 发布逻辑；省略回调时 `require_approved()` 抛 `ApprovalRequiredError` 置 `BLOCKED_HITL` 返回（`test_95p_06` 实证）。 |
| 12 | 发布失败后是否能安全恢复？ | **FAILED（存在 P0 漏洞）** | ① `publish_release` 抛错时（L738-744）确实捕获并置 `UNKNOWN_PENDING_RECONCILIATION`；② **但若进程重启后用同一 `request_id` 重调 `loop.execute(req)`，L669 的 `hitl.request_gate()` 会直接把 `UNKNOWN` 覆写回 `PENDING_APPROVAL`！** ③ 若在 `publish_release` 成功后、`mark_execution_completed`（L768）前崩溃，`status` 仍为 `APPROVED`（非 `UNKNOWN`），重入可直接重复执行。 |
| 13 | Release 是否具有不可变版本标识？ | **VERIFIED** | `ContentReleaseManager.create_draft_release()`（`release_manager.py:258-262`）拒绝覆盖已存在 `release_id`，并为每个快照计算单文件 SHA-256、`bundle_sha256` 与 `manifest_sha256`（CLI 产出 `rel_cand_ubl_20261224_171539_73b9eb`，`manifest_sha256=d8578f9e...`、`bundle_sha256=3506d44e...`）。 |
| 14 | Trace 是否关联完整执行链？ | **VERIFIED_WITH_LIMITATIONS** | `unified_run_ubl_20261224_171539_73b9eb.json` 完整记录了 `run_id`、`request_id`、`steps[]`（7 步）、`hitl_audit_tail`、`crn_before/after` 与 `manifest/bundle_sha256`。**缺陷**：L412 先序列化 `result.to_dict()` 再在 L414 赋值 `result.trace_path`，导致 Trace JSON 文件内部 `"trace_path": null`；且独立调用 `rollback_to_baseline()` 不追加写回原 Trace（Trace 内 `"rollback_verified": false`）。 |
