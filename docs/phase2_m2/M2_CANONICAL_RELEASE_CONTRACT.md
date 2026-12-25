# M2 规范发布契约与哈希校验规范 (`M2_CANONICAL_RELEASE_CONTRACT.md`)

- **契约来源**：M1 已验收发布的 `apps/forge_backend/game_data/release/` 与 `data/releases/`（本阶段严禁修改 M1 协议）
- **当前基线 Active Release**：`rel_m1_copy_aligned_v1`
- **状态**：`PASS`

---

## 1. 交付目录契约

```text
<ReleasesRoot>/
├── active_release.json                  # 原子发布指针
└── snapshots/
    └── <active_release_id>/
        ├── manifest.json                # 不可变清单（含 file_sha256 & bundle_sha256）
        ├── card_catalog.json            # 24 张卡牌实体
        ├── liaozhai_bestiary.json       # 5 波 10 妖魔实体
        └── liaozhai_events.json         # 4 奇遇 12 选项实体
```

---

## 2. UE5 侧必须执行的 12 项完整性校验

UE5 Runtime Adapter（纯标准库实现，不依赖 `apps/forge_backend`）按以下严格顺序校验，任意一步失败立即 Fail-Closed：

| 序号 | 校验项 | 精确规则 | 失败错误码 |
|---:|---|---|---|
| 1 | Pointer 文件存在 | `<ReleasesRoot>/active_release.json` 存在 | `RELEASE_NOT_FOUND` |
| 2 | Pointer 结构合法 | 有效 UTF-8 JSON 对象，含 `active_release_id`, `content_version`, `schema_version`, `bundle_sha256`, `manifest_sha256` | `INVALID_POINTER` |
| 3 | `active_release_id` 防穿越 | 匹配 `^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$` 且不含 `..`、`/`、`\` | `INVALID_POINTER` |
| 4 | Snapshot 目录存在 | `snapshots/<active_release_id>/` 存在且在 `snapshots/` 内 | `RELEASE_NOT_FOUND` |
| 5 | Manifest 文件存在且合法 | `manifest.json` 存在且可解析为 JSON 对象 | `RELEASE_NOT_FOUND` / `IO_ERROR` |
| 6 | **Manifest SHA-256 精确匹配** | `SHA256(manifest.json 原始字节) == pointer.manifest_sha256`（不经反序列化重排，防止空格/换行差异） | `MANIFEST_HASH_MISMATCH` |
| 7 | Release 生命周期状态 | `manifest.release_status == "PUBLISHED"` 且 `manifest.validation_status == "PASSED"` | `INVALID_POINTER` |
| 8 | Schema 版本受支持 | `manifest.schema_version == pointer.schema_version == "liaozhai-game-data-v1"` | `UNSUPPORTED_SCHEMA_VERSION` |
| 9 | 全部必要实体文件存在 | `entity_files` 中的 `cards`, `bestiary`, `events` 对应文件全部存在且位于快照目录内 | `RELEASE_NOT_FOUND` |
| 10 | **逐文件 SHA-256 精确匹配** | 对每个必要文件 `SHA256(文件原始字节) == manifest.file_sha256[fname]` | `FILE_HASH_MISMATCH` |
| 11 | **Canonical Bundle SHA-256 匹配** | 按 M1 规范 JSON 算法（NFC 规范化字符串、排序键、整数浮点归一化、`separators=(",",":")`、`ensure_ascii=False`）计算包体哈希并同时匹配 `manifest.bundle_sha256` 与 `pointer.bundle_sha256` | `FILE_HASH_MISMATCH` |
| 12 | 实体字段、唯一性与非空校验 | 非空卡牌列表（否则 `EMPTY_RELEASE`）；无重复 `card_id`（否则 `DUPLICATE_ENTITY_ID`）；全部枚举在 17 项真实 `SupportedStatusCmd` 内、拒绝 `hp_cost` 与危险键（否则 `INVALID_ENTITY_DATA`） | `EMPTY_RELEASE` / `DUPLICATE_ENTITY_ID` / `INVALID_ENTITY_DATA` |

---

## 3. 路径配置契约（零开发机绝对路径硬编码）

`ReleaseLocator` 解析顺序：
1. 显式参数 `releases_root`（用于自动化测试与依赖注入）；
2. 环境变量 `AEGISFORGE_RELEASES_ROOT`；
3. UE 工程配置 `ue5_rift_echoes/Config/DefaultGame.ini` 节 `[/Script/AegisForge.ReleaseSettings]` 键 `ReleasesRoot`（相对 UE 项目目录解析，默认 `../data/releases`）；
4. 相对路径自动发现（项目根目录 `../data/releases`，或独立打包分发目录 `<ProjectDir>/ContentReleases`）。

**交付边界说明**：本地研发态采用共享目录 `../data/releases` 交付；若未来进入独立打包客户端分发，只需将目标 Release 快照与 `active_release.json` 复制到 `<ProjectDir>/ContentReleases` 并更新 `DefaultGame.ini` 即可无缝切换，无需改代码。
