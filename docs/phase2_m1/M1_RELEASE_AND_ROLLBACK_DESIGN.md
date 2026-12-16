# M1-3 不可变版本快照、原子发布与安全回滚设计 (`M1_RELEASE_AND_ROLLBACK_DESIGN.md`)

- **核心实现**：
  - `apps/forge_backend/game_data/release/manifest.py`（提交 `cc7dee1`）
  - `apps/forge_backend/game_data/release/release_manager.py`（提交 `0ff2a70`）
  - `apps/forge_backend/game_data/loaders/canonical_loader.py`（提交 `0ff2a70`）
- **存储目录**：`data/releases/`
- **状态**：`PASS`（本地单机文件系统原子切换与回滚机制已实测验证；多机分布式边界已显式声明）

---

## 1. 目录拓扑与不可变性不变量

```text
data/releases/
├── active_release.json                  # 单一原子指针（ActiveReleasePointer）
├── release_audit.jsonl                  # 追加写审计账本（fsync 落盘）
└── snapshots/
    ├── rel_m1_baseline_v0/              # 不可变基线快照（禁止覆盖/修改）
    │   ├── card_catalog.json
    │   ├── liaozhai_bestiary.json
    │   ├── liaozhai_events.json
    │   ├── manifest.json                # 含全文件 SHA-256、bundle_sha256、状态、审批记录
    │   └── validation_report.json
    └── rel_m1_copy_aligned_v1/          # 不可变文案对齐快照（parent=rel_m1_baseline_v0）
        └── ...
```

**不变量**：
1. 已存在的 `release_id` 严禁重复创建或覆盖（抛出 `ReleaseAlreadyExistsError`）；
2. `release_id` 受白名单正则 `^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$` 与目录穿越校验双重约束；
3. 创建草稿快照先写入临时目录 `.staging.<release_id>.<uuid>/`、对每个文件执行 `flush + os.fsync`，全部落盘后再 `os.replace(staging_dir, final_dir)`；中途失败自动清理 `.staging.*`，**绝不遗留半发布快照**。

---

## 2. 严格发布状态机

```mermaid
stateDiagram-v2
    [*] --> DRAFT: create_draft_release()
    DRAFT --> VALIDATED: validate_release() [passed=True]
    DRAFT --> REJECTED: reject_release()
    VALIDATED --> APPROVED: approve_release() [validation_status=PASSED]
    VALIDATED --> REJECTED: reject_release()
    APPROVED --> PUBLISHED: publish_release() [lock + SHA-256 + atomic swap]
    APPROVED --> REJECTED: reject_release()
    PUBLISHED --> [*]
    REJECTED --> [*]
```

- 任何跨状态跳转（如 `DRAFT → APPROVED`、`DRAFT → PUBLISHED`、`VALIDATED → PUBLISHED`）均被 `validate_release_transition` 拒绝（`ReleaseStateError`）；
- `validate_release` 失败时 `validation_status="FAILED"` 且停留在 `DRAFT`，无法进入 `APPROVED` 或 `PUBLISHED`。

---

## 3. 单提交点原子切换与并发锁协议

### 3.1 排他锁冲突处理
`publish_release` 与 `rollback_to_release` 均通过 OS 级原子创建 `os.open("active_release.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY)` 获取排他锁：
- 若另一发布/回滚操作正在进行，立即抛出 `ReleaseConflictError`，**绝不静默覆盖或交错写入**；
- `finally` 块 guaranteed 释放锁文件。

### 3.2 提交点顺序（修复并消除读并发撕裂窗口）
`publish_release` 采用“**先封存快照清单、后原子翻指针**”两步协议，并以 `os.replace(tmp, active_release.json)` 作为唯一原子提交点：
1. 重验全部实体文件 SHA-256 与 `bundle_sha256`（篡改则抛出 `CorruptedReleaseError`，旧指针零影响）；
2. 备份 `original_manifest_bytes`，原子封存 `manifest.json`（`release_status="PUBLISHED"`）并计算 `manifest_sha256`；
3. 将 `ActiveReleasePointer` 写入同目录 `.active_release.json.tmp.<uuid>` → `flush()` + `os.fsync(fd)` → `os.replace(tmp, active_release.json)`；
4. 若第 3 步失败（磁盘错误/异常注入）：清理临时文件、将 `manifest.json` 原子回退至 `original_manifest_bytes`（保持 `APPROVED` 可安全重试）、记录 `SWITCH_FAILED` 审计条目；旧 `active_release.json` 全程毫发无损！

### 3.3 非破坏性回滚 (`rollback_to_release`)
- 仅允许回滚到存在、状态为 `PUBLISHED` 且 `validation_status="PASSED"`、且**全部实体文件与 `bundle_sha256` 实时重算通过**的历史快照；
- 仅通过 `tmp → fsync → os.replace` 改写 `active_release.json`（`switch_type="ROLLBACK"`），**绝不修改任何历史快照文件**。

---

## 4. 文件系统原子性边界（如实声明）

- **已证明保证（Windows NTFS 单机本地环境）**：同目录 `fsync + os.replace` 与 `O_CREAT | O_EXCL` 排他锁保证单机并发下零半写 JSON、零脏读、零静默覆盖。
- **未覆盖边界（设计边界）**：Windows NTFS 不支持 POSIX 目录级 `fsync(dir_fd)`（断电级持久性依赖底层存储刷新策略）；多主机/跨节点共享部署需将锁与指针迁移至关系型数据库行锁/CAS 或分布式协调服务（Phase 2 后续演进项，当前 `DESIGNED_NOT_IMPLEMENTED`）。
