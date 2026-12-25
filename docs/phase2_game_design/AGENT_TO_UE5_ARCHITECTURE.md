# AGENT_TO_UE5_ARCHITECTURE — Agent 与 UE 5.9 集成架构方案对比与安全边界

> **架构铁律**：Agent **绝不允许**执行任意 Python、Shell、蓝图节点编辑或无约束编辑器命令。所有写入型工具必须具备：严格 Pydantic Schema、参数校验、L0–L4 权限策略、L4 人工审批、幂等键、审计日志、失败恢复与回滚策略。

---

## 一、四种 Agent ↔ UE 5.9 集成方案深度对比

| 评估维度 | 方案 1：后端生成版本化结构化数据文件，UE5 读取（**推荐主通道**） | 方案 2：UE5 通过 HTTP/WebSocket 实时请求后端 | 方案 3：UE5 原生 DataTable / DataAsset 管线导入 | 方案 4：Agent 通过受控工具直接调用 UE 编辑器 API / Remote Control |
|---|---|---|---|---|
| **安全性** | **最高**：后端仅写沙箱/版本发布目录，经 L4 审批后原子切换指针；UE5 只读消费，零任意代码执行风险 | **中**：UE5 运行时直接拉取易受未审批草稿或网络注入影响（当前 `rift_table_game.py:58` 直调锻造即无 L4 审批） | **高**：UE 原生强类型 Struct 校验，但需走 Editor 导入/Reimport 触发 `.uasset` 写盘 | **最低（高危）**：若开放通用 Python/Remote Control 执行极易演变为 RCE 或破坏关卡 `.umap` |
| **稳定性** | **最高**：离线可玩、零网络抖动、与 CI 和 `balance_auditor.py` 共享 100% 同一文件 | **低中**：依赖常驻后端在线，断网或超时易卡死游戏帧率/PIE | **高**：打包运行时零外部依赖；但编辑器批量 Reimport 期间偶发卡顿/锁文件 | **低**：强依赖 UE 5.9 编辑器在线且端口 `:30010`/`:8000` 存活（当前即离线），易崩溃 |
| **可维护性** | **最高**：JSON + Manifest 可 Git Diff、可 SHA-256 校验、可 `O(1)` 指针回滚 | **中**：前后端接口耦合，调试状态分散 | **中高**：符合大厂原生工作流，但二进制 `.uasset` 难以做文本 Diff | **低**：强绑定 UE 5.9 特定小版本 Python API，跨版本脆弱 |
| **调试难度** | **最低**：纯 JSON + 纯 Python 共享战斗核即可在 CI 复现 95% 逻辑问题 | **中**：需同时抓包与查双端日志 | **中**：需在 UE Content Browser 检查导入日志 | **最高**：编辑器无头/GUI 状态复杂，日志定位耗时 |
| **开发成本** | **最低（3–5 天）**：直接对接现有 `rift_table_game.py` 的 `_load_card_catalog()` / `_load_liaozhai_waves()` | **低**（但治理改造成本高） | **中（1–2 周）**：需定义 UE Struct + Commandlet/Editor Import 脚本 | **高（2–3 周）**：需构建白名单命令代理与崩溃看门狗 |

---

## 二、推荐混合架构：**方案 1（主数据契约通道）+ 方案 4 受控只读/白名单验证通道（辅助）**

> 远期（Phase 3+）再叠加方案 3（自动导入 UE 原生 `UDataTable` `.uasset` 资产用于打包发布），Phase 2 避免提前背负二进制 `.uasset` 合并冲突包袱。

```mermaid
flowchart TB
    subgraph ControlPlane["FastAPI + CopilotOrchestrator (Phase 1.5 已加固底座)"]
        ORCH["CopilotOrchestrator\n(LangGraph + SQLite Checkpoint + SQL CAS)"]
        LLM["StructuredLLMProvider\n(1 真实模型 + DeterministicStub 降级)"]
        POL["PolicyEngine (L0-L4)\n+ TX-Reserve / TX-Complete"]
        QG["GDD 7维确定性质量门禁\n+ 4层防永动机校验"]
        SIM["Paired CRN Simulator\n(调用 apps/liaozhai_combat_kernel)"]
        PUB["L4 Governed Publisher\n(写版本快照 + active_release.json 原子指针)"]
    end

    subgraph VersionedStore["版本化内容真源 (Git 可审计 / O(1) 回滚)"]
        REL["data/releases/rel_YYYYMMDD_NNN/\n- gdd_spec.json & GDD.md\n- card_catalog.json\n- liaozhai_bestiary.json\n- manifest.json (含 approval_id & sha256)"]
        PTR["data/releases/active_release.json"]
    end

    subgraph UE5["UE 5.9 RiftEchoes (严格受控边界)"]
        LOAD["RiftTableRuntime 只读加载器\n(读取 active_release.json -> 卡池/妖魔/奇遇)"]
        RO_BRIDGE["UE59只读/白名单验证桥\n(仅允许: check_assets / reload_release / run_pie_smoke / collect_logs)"]
    end

    ORCH --> LLM
    ORCH --> QG
    ORCH --> SIM
    ORCH --> POL
    POL -->|L4 人工批准 + payload_hash 校验| PUB
    PUB --> REL
    PUB --> PTR
    PTR -.只读加载.-> LOAD
    ORCH -.L2 只读检查/白名单验证.-> RO_BRIDGE
```

---

## 三、Phase 2 受控工具白名单与治理契约

| 工具名 | 权限级别 | 副作用 | 幂等键作用域 | 审批与回滚要求 |
|---|---|---|---|---|
| `design.read_game_baseline` | **L0** | 否 | `(tenant, task, key)` | 读取当前 `active_release`、24 张卡、5 波妖魔、4 奇遇与战斗核常量 |
| `design.draft_gdd_and_entities` | **L1** | 否 | `(tenant, task, key)` | 调用 `StructuredLLMProvider`（或 Stub）产出结构化 `GDDDocumentSpec` + 候选实体补丁（仅返回内存/任务态，**不写磁盘**） |
| `design.run_gdd_quality_gate` | **L2** | 否 | `(tenant, task, key)` | 运行 7 维确定性质量门禁与 4 层防永动机检查，输出 `GDDQualityGateReport` |
| `design.run_paired_crn_sim` | **L2** | 否 | `(tenant, task, key)` | 基于 `liaozhai_combat_kernel` 跑基准 vs 候选配对 CRN 仿真（三流派 × 指定劫数），输出胜率、差值 $\Delta$ 与 95% CI |
| `design.stage_release_candidate` | **L3** | 是（隔离目录） | `(tenant, task, key)` | 经 L3 隔离分支守卫校验，在 `data/releases/staging/<task_id>/` 生成不可变候选包与 Diff（**不切换 `active_release.json`**） |
| `design.publish_approved_release` | **L4** | 是（生效发布） | `(tenant, task, key)` | **强制 L4 审批 + `payload_hash` 绑定 `bundle_sha256` + `TX-Reserve`**；原子写入版本快照并切换 `active_release.json`；失败或异常进入 `UNKNOWN_OUTCOME` 禁自动重放；附 `design.rollback_release`（L4）一键切回 `parent_release_id` |
| `ue5.verify_release_assets` | **L2** | 否（只读） | `(tenant, task, key)` | 离线核查实体引用的 `/Game/RiftTable/...` 材质/贴图/音频路径清单；若 UE 5.9 在线，调用白名单只读检查与 PIE 冒烟并采集日志（离线时诚实标 `UE_OFFLINE / NOT_RUN`，绝不伪造 PASS） |
