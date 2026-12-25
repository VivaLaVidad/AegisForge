# M1-2 数据真源审计与双真源消除报告 (`M1_DATA_SOURCE_AUDIT.md`)

- **相关提交**：`61b2f28`（统一加载器）、`dfb6081`（消除硬编码与统一接入）、`432bb65`（无环解耦）、`0ff2a70`（Active Release 强校验）
- **状态**：`PASS`（后端单一可信真源已建立；UE5 受保护目录按规范零修改，留待 M5 对接）

---

## 1. M1 实施前的结构性双真源诊断

Stage C 审计曾指出 `FIELD_DIFF_COUNT=0`（当时字段值碰巧一致），但**字段暂时相同 ≠ 单一真源**。经源码逐行追踪，M1 实施前存在 4 条互相割裂的数据维护通道：

| 旧通道位置 | 旧实现方式 | 风险类型 | 修改 A 是否自动同步 B？ |
|---|---|---|---|
| `apps/forge_backend/services/card_art_renderer.py:70-465` | 396 行硬编码 Python 字面量 `CARD_CATALOG = [...]` | **结构性双真源** | 否 |
| `apps/forge_backend/services/balance_auditor.py:20,30,343` | 从 `card_art_renderer` 导入硬编码 `CARD_CATALOG`，同时硬编码绝对路径读 `data/liaozhai_bestiary.json` | **跨服务耦合 + 绕过发布版本** | 否 |
| `apps/forge_backend/copilot/tools.py:126,144` | 硬编码直读 `ue5_rift_echoes/RawAssets/card_catalog.json` | **耦合 UE5 资产目录** | 否 |
| `ue5_rift_echoes/RawAssets/card_catalog.json` | UE5 客户端静态 JSON | 受保护目录（M1 严禁修改） | 留待 M5 接入 Active Pointer |

---

## 2. M1 建立的唯一权威数据加载链

新增 `apps/forge_backend/game_data/loaders/canonical_loader.py`（`CanonicalGameDataLoader`），解析优先级与安全不变量如下：

1. **优先读取 `data/releases/active_release.json`**：
   - 验证 `active_release_id` 合法性与路径防穿越；
   - 校验 `manifest.json` 的 `manifest_sha256` 与 `release_status == "PUBLISHED"` 且 `validation_status == "PASSED"`；
   - 逐一重算 `card_catalog.json`、`liaozhai_bestiary.json`、`liaozhai_events.json` 的 SHA-256 并与 `manifest.file_sha256` 比对；
   - **Fail-Closed 原则**：若 Active Release 损坏、缺失或哈希不匹配，立即抛出 `CanonicalDataSourceError`，**严禁静默回退到旧数据或硬编码常量**。
2. **仅当无 `active_release.json` 时**，从 `data/canonical/` 加载并通过严格 Pydantic Schema 校验。

---

## 3. 后端全部消费方改造清单

| 模块文件 | 改动内容 | 代码行数变化 | 验证结果 |
|---|---|---:|---|
| `apps/forge_backend/services/card_art_renderer.py` | 删除 396 行硬编码 `CARD_CATALOG`，改为 `load_canonical_card_dicts()`；`generate_all_tabletop_art` 动态读取最新规范目录 | `+5 / -397` | `PASS`（保留 `CARD_CATALOG` 导出兼容旧测试） |
| `apps/forge_backend/services/balance_auditor.py` | 移除对 `card_art_renderer` 与硬编码 `BESTIARY_PATH` 的依赖，直接调用 `load_canonical_card_dicts()` 与 `load_canonical_bestiary_waves()` | `+6 / -6` | `PASS`（零回归，解除对 PIL/NumPy 依赖） |
| `apps/forge_backend/copilot/tools.py` | `_read_project_status` 与 `_run_isolated_mock_check` 改为 `CanonicalGameDataLoader(repo_root=self._repo_root)` | `+7 / -6` | `PASS`（兼顾 Phase 1.5 空 `tmp_path` 单元测试） |
| `apps/forge_backend/game_data/balance/crn_simulator.py` | 原生基于 `CanonicalGameDataLoader` 加载并记录 `release_source` 与 `bundle_sha256` | 新增 | `PASS` |

---

## 4. 受保护边界与 M5 待接管边界（如实声明）

- `ue5_rift_echoes/` 保持 `DIFF=0`（严格遵守 M1 保护边界）。因此当前 `ue5_rift_echoes/RawAssets/card_catalog.json` 仍保留历史基线副本（含旧文案）；
- **后端研发与仿真侧**（`card_art_renderer`、`balance_auditor`、`copilot/tools`、`crn_simulator`）已 100% 消除双真源并由 `tests/test_m1_single_source_of_truth.py` 回归锁定；
- UE5 客户端切换为读取 `data/releases/active_release.json` 明确规划在 **Phase 2 M5（UE5 纵向切片集成）** 中经批准后实施。
