# Phase 15 — 验收与限制报告
## 最终裁决：`PASS WITH LIMITATIONS`

- **真人试玩状态**：`HUMAN_PLAYTESTED = NOT_VERIFIED`
- **视觉基线保护**：`visual-baseline-approved`（`d81a44a`）143/143 资产 `gate_passed: true, violations_count = 0`。
- **默认正式版保护**：`data/releases/active_release.json` 保持 `rel_m1_copy_aligned_v1` 零改动。

---

## 一、诚实局限性与未完成项

1. **UE 5.9 D3D12 GUI PIE 实机验收（`rel_p15`）**：本轮启动 `UnrealEditor.exe`（`PID=2208`）在 115 秒超时限制内未完成退出，未生成 `artifacts/phase15/phase15_ue5_pie_evidence.json`，`qa_agent_report.json` 如实记录 `overall_qa_passed = false`（Phase 14 基线 PIE 6/6 截图仍完整保留于 `artifacts/phase14/p1/`）。
2. **真人试玩（`HUMAN_PLAYTESTED = NOT_VERIFIED`）**：尚未组织 3 名未参与开发的玩家完成实机试玩。

### 标准化真人试玩记录模板（待执行）
| 试玩者 | 首次理解规则耗时 | 不理解的术语 | 关键决策是否清晰 | 最喜欢的机制 | 最难理解的机制 | 愿意再开一局 | 愿意推荐 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 玩家 A | | | | | | | |
| 玩家 B | | | | | | | |
| 玩家 C | | | | | | | |

---

## 二、一键回滚方法

- 切换回 Phase 14 平衡版：`AEGISFORGE_RELEASE_CHANNEL=phase14`
- 切换回默认正式版：`AEGISFORGE_RELEASE_CHANNEL=default`（或删除环境变量）
- 代码回滚：`git checkout feat/phase3-playable-vertical-slice` 或 `git checkout visual-baseline-approved`
