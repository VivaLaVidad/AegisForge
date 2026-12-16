# M2 UE5.9 Runtime Adapter 架构设计 (`M2_RUNTIME_ADAPTER_DESIGN.md`)

- **目标模块**：`ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py`
- **配置文件**：`ue5_rift_echoes/Config/DefaultGame.ini` (`[/Script/AegisForge.ReleaseSettings]`)
- **状态**：`PASS`

---

## 1. 分层职责与解耦边界

```text
AegisForge 平台侧 (M1)                        UE 5.9 运行时侧 (M2)
──────────────────────                        ─────────────────────
data/releases/active_release.json    ──────►  ReleaseLocator (DI > Env > DefaultGame.ini > Relative)
data/releases/snapshots/<id>/        ──────►  ManifestIntegrityVerifier (12项校验 + SHA-256 + Timing)
                                                    │
                                                    ▼
                                              RuntimeCardFactory (17枚举/范围/危险键/去重校验)
                                                    │
                                                    ▼
                                              RuntimeContentRegistry (RLock 原子替换 + Last-Known-Good)
                                                    │
                                                    ▼
                                              RiftTableRuntime / RiftTableHUD (只读消费 + 溯源呈现)
```

**三大架构红线**：
1. **零后端依赖**：`runtime_release_adapter.py` 仅使用 Python 标准库（`ast` 回归测试强制拦截 `apps`、`pydantic`、`fastapi`、`sqlalchemy`、`langgraph`、`unreal`），可在 UE 5.9 嵌入式 Python 3.13 与外部 CI 独立运行；
2. **零开发机硬编码路径**：`runtime_release_adapter.py` 与 `rift_table_game.py` 中全面清零 `D:\Workspace\AegisForge` 绝对路径；
3. **Fail-Closed 与 Last-Known-Good**：新 Release 校验失败时，绝不加载半套数据、绝不静默退回旧硬编码目录、绝不破坏已加载的 Last-Known-Good 运行时快照，并显式通过 `ReleaseLoadResult` 暴露错误码与回退标记。

---

## 2. 统一错误码模型 (`ReleaseErrorCode`)

| 错误码 | 触发条件 |
|---|---|
| `OK` | 全部 12 项契约与实体校验通过 |
| `RELEASE_NOT_FOUND` | Pointer、快照目录、Manifest 或任一必要实体文件缺失 |
| `INVALID_POINTER` | Pointer JSON 损坏、缺少必填字段、`release_id` 越权/非法、状态非 `PUBLISHED`/`PASSED` |
| `MANIFEST_HASH_MISMATCH` | `SHA256(manifest.json 原始字节) != pointer.manifest_sha256` |
| `FILE_HASH_MISMATCH` | 任意实体文件原始字节 SHA-256 或 Canonical `bundle_sha256` 不匹配 |
| `UNSUPPORTED_SCHEMA_VERSION` | Pointer 或 Manifest 的 `schema_version != "liaozhai-game-data-v1"` |
| `INVALID_ENTITY_DATA` | 卡牌字段缺失/越界、未知 `apply_status` 枚举、拼写错误 `hp_cost`、危险键或 JSON 损坏 |
| `DUPLICATE_ENTITY_ID` | 卡牌列表出现重复 `card_id` |
| `EMPTY_RELEASE` | 卡牌列表为空 |
| `IO_ERROR` | 文件系统 I/O 异常或未预期异常 |
