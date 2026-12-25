# M2 集成方案对比与选型评审 (`M2_INTEGRATION_OPTIONS.md`)

- **状态**：`PASS`（选定 **方案 A：零后端依赖纯标准库 UE5 原生插件 Runtime Adapter**）

---

## 1. 候选方案对比

| 维度 | **方案 A（选定）：UE5 插件内独立纯标准库 Runtime Adapter** | 方案 B：引入 UE5 C++ `Source/` 模块 | 方案 C：让 UE5 直接 import `apps/forge_backend` |
|---|---|---|---|
| 兼容 Zero-Compiler 红线 | **完全兼容**（`test_ue59_uproject_enforces_zero_compiler_target_allow_list` 保持 `PASS`） | **直接违背红线**（需新增 `Source/`、`.Build.cs`、MSVC 工具链并破坏现有测试） | 兼容，但违背解耦要求 |
| 脱离 AegisForge 后端 Python 环境 | **完全独立**（仅用 Python 标准库，UE 5.9 嵌入式 Python 3.13 原生零依赖运行） | 独立 | **强耦合**（UE 5.9 嵌入式 Python 3.13 不含 `pydantic`/`fastapi`/`sqlalchemy`，导入必崩！） |
| 校验能力完整度 | **100% 精确复用 M1 哈希规范**（Pointer/Manifest/Per-File/Canonical Bundle SHA-256 + 17 项状态枚举） | 需手工重写 NFC Unicode 规范化 JSON，开发成本高且易引入哈希偏差 | 耦合后端包 |
| 对现有 `rift_table_game.py` 侵入度 | **极小**（仅替换数据入口 + 新增 HUD 溯源标签与悬停检视器，零改动战斗公式） | 需跨 C++/Python 桥接重写 `RiftTableRuntime` | 侵入较小但运行时易崩溃 |
| 企业级演进路径 | 清晰的“AegisForge 发布契约 ↔ UE5 Runtime Adapter”解耦边界，未来若转 C++ 打包客户端可按同等接口平移 | 现阶段过度工程 | 无法走向生产 |

---

## 2. 选型结论

采用 **方案 A**：在 `ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/runtime_release_adapter.py` 中实现完全自包含、零第三方依赖的 UE5 Runtime Adapter，并通过 `DefaultGame.ini` 配置 `ReleasesRoot=../data/releases` 与 `VerticalSliceCardId=CARD_EmberSlash`，先完成 `CARD_EmberSlash` 单卡端到端接入与验证，再逐步面向后续阶段开放全量实体管理。
