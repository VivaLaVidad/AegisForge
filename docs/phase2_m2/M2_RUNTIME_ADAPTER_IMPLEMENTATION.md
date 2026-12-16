# M2 UE5.9 Runtime Adapter 实现说明 (`M2_RUNTIME_ADAPTER_IMPLEMENTATION.md`)

- **核心文件**：
  - `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py`（712 行，提交 `910e574`、`3fe5103`、`bff366d`）
  - `ue5_rift_echoes/Config/DefaultGame.ini`（提交 `910e574`）
- **状态**：`PASS`

---

## 1. 核心类与方法索引

| 类 / 函数 | 行号范围 | 职责 |
|---|---|---|
| `ReleaseErrorCode` | `L26-L37` | 10 项标准化失败安全错误码（`StrEnum`） |
| `ReleaseLocator` | `L74-L137` | 4 级优先级定位（`explicit_arg` → `AEGISFORGE_RELEASES_ROOT` → `DefaultGame.ini` → 相对路径） |
| `LoadTimingMetrics` | `L140-L159` | 细粒度毫秒耗时拆解（`pointer_ms`, `manifest_ms`, `hash_ms`, `parse_ms`, `build_ms`, `total_ms`） |
| `compute_canonical_bundle_sha256` | `L195-L220` | 纯标准库逐位复刻 M1 NFC 规范化 + 排序键 + 整数浮点归一化 SHA-256，与 M1 `rel_m1_copy_aligned_v1` 实测比特级一致 |
| `ManifestIntegrityVerifier` | `L240-L470` | 严格执行 M1 发布契约全部 12 项校验（零静默降级、防路径穿越） |
| `RuntimeCardEntity` & `RuntimeCardFactory` | `L558-L760` | 冻结不可变卡牌运行时 DTO，校验 17 项真实 `SupportedStatusCmd`、保留 `self_cost_hp`/`break_power`/`extensions`、拦截 `hp_cost`/危险键/重复 ID/空包 |
| `RuntimeContentRegistry` | `L825-L960` | `threading.RLock` 保护的原子快照替换与 Last-Known-Good (LKG) 保持 |

---

## 2. 关键实现细节

1. **原始字节哈希对齐**：`ManifestIntegrityVerifier` 直接对 `manifest.json`、`card_catalog.json`、`liaozhai_bestiary.json`、`liaozhai_events.json` 的原始磁盘字节流计算 SHA-256，彻底规避不同 Python/JSON 序列化器在空格或换行上的哈希漂移。
2. **原子构建后切换**：`RuntimeContentRegistry.load_active_release()` 在锁外完整构建新的不可变 `RuntimeReleaseSnapshot`，全部 24 卡 + 5 波 + 4 奇遇校验通过后才在 `self._lock` 内单步替换 `self._active_snapshot`，确保游戏运行期间绝不会读取到半套状态。
3. **无敏感信息日志**：`ReleaseLoadResult.to_log_dict()` 仅输出 Release ID、内容版本、SHA-256、计数、错误码、失败文件与耗时，不输出任何密钥、Token 或环境变量值。
