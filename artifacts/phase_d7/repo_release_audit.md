# AegisForge 开源发布级脱敏与仓库卫生审计报告

- **审计时间**: `2026-12-25T03:54:36.547063+00:00` | **Git 跟踪文件数**: `1719`（文本深度扫描 `720` 份）
- **总体裁决**: **`PASS · 可安全开源发布`**

| 审计项 | 实测结果 | 红线要求 | 状态 |
| :--- | :---: | :---: | :---: |
| 明文 API Key / 私钥泄漏 | **`0`** | `0` | PASS |
| `.env` 文件是否被 Git 跟踪 | **`False`** | `False` | PASS |
| 活跃源码/配置/文档个人路径硬编码 (`Users\29771`) | **`0`** | `0` | PASS |
| `.gitignore` 关键目录/密钥覆盖缺失 | **`0`** | `0` | PASS |
| 历史只读 SHA-256 封印快照溯源字段说明 | `8` 条（无密钥，保留哈希完整） | 透明披露 | DOCUMENTED |

## 历史只读 SHA-256 封印快照透明说明
以下 4 份早期 Phase 6–8 `data/nightwatch_releases/snapshots/*/manifest.json` 含只读 `source_path` 元数据，受 `test_p6/p7/p8` SHA-256 哈希锁保护且不含任何密钥，按不可变审计原则保持原样未篡改：
- `data/nightwatch_releases/snapshots/nw_rel_v1_lantern_wraith/manifest.json:16`
- `data/nightwatch_releases/snapshots/nw_rel_v2_shadow_yaksha/manifest.json:16`
- `data/nightwatch_releases/snapshots/nw_rel_v2_shadow_yaksha/manifest.json:43`
- `data/nightwatch_releases/snapshots/nw_rel_v2_shadow_yaksha/manifest.json:66`
- `data/nightwatch_releases/snapshots/nw_rel_v3_paper_puppet/manifest.json:16`
- `data/nightwatch_releases/snapshots/nw_rel_v3_paper_puppet/manifest.json:39`
- `data/nightwatch_releases/snapshots/nw_rel_v4_blood_mask/manifest.json:16`
- `docs/red_team_audit/TEST_COVERAGE_TRUTH_AUDIT.md:15`
