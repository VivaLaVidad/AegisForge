# STAGE_C_RUNTIME_STATUS — 本地 `:8080` 与 `PID 14984` 运行态独立核验报告

> **操作纪律**：严格只读检查——**未终止、未重启、未替换 `PID 14984`**，未启动任何新常驻进程。  
> **核验时间**：2026-12-14

---

## 一、原始系统探针证据

1. **进程查询 (`Get-CimInstance Win32_Process -Filter "ProcessId=14984"`)**：
   - `PID=14984`
   - `Created=12/14/2026 03:06:23`
   - `Cmd="D:\Python1\python.exe" -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8080`
2. **端口监听 (`Get-NetTCPConnection -LocalPort 8080 -State Listen`)**：
   - `LocalAddress=127.0.0.1`, `LocalPort=8080`, `OwningProcess=14984`（无其他进程监听 `:8080`）。
3. **只读 HTTP 健康探测 (`GET http://127.0.0.1:8080/health`)**：
   - 返回 `200 OK`：`{"status":"ok","art_style_preset":"handcrafted_clockwork_diorama","compute_mode":"A","ue5_adapter_mode":"mock","bundle_sha256":"3159d7d40df331e522b4c86e05427f6ae313f88c219819210d89e6214f2ddbcf"}`
4. **只读 OpenAPI 路由探测 (`GET http://127.0.0.1:8080/openapi.json`)**：
   - `TOTAL_ROUTES=38`, **`COPILOT_ROUTES=0`**。

---

## 二、五项独立状态严格分列（严禁混为一谈）

| 指标 | 状态 | 实测证据说明 |
|---|---|---|
| **`PROCESS_ALIVE`** | **`TRUE`** | `PID 14984` 持续运行，启动时间为 `2026-12-14 03:06:23`（早于 Phase 1 / Phase 1.5 提交）。 |
| **`PORT_LISTENING`** | **`TRUE`** | `127.0.0.1:8080` 唯一由 `PID 14984` 监听。 |
| **`HTTP_HEALTHY`** | **`TRUE`** | `GET /health` 返回 HTTP `200` 与合法 JSON（仅代表旧版进程本身可响应）。 |
| **`ROUTES_COMPATIBLE`** | **`FALSE`** | 仅暴露旧版 38 条路由，**完全不含 Phase 1 / Phase 1.5 的 10 条 `/api/v1/copilot/*` 路由**。 |
| **`RUNNING_CODE_VERSION_VERIFIED`** | **`FALSE`** | 可明确证实其运行的**不是**当前 `feat/phase1.5-hardening` (`b699791`) 代码；Live `:8080` 上 Phase 1.5 的 38+10 联合兼容性严格保持 **`NOT_VERIFIED`**。 |

> **附注**：此前 Part C 快速核验中使用 `netstat -ano | Select-String ":8080"` 输出为空属工具过滤/瞬态差异，本次通过 `Get-NetTCPConnection` 与真实 `GET /health`、`/openapi.json` 交叉实证，已彻底查清 `PID 14984` 在 2026-12-14 审计时确在监听 `127.0.0.1:8080` 且为旧版 38 路由实例。

---

## 三、宿主服务重启后的实时状态补充（2026-12-16 22:22 实测）

- **外部事件**：2026-12-16 22:20（UTC 14:20）宿主 Agent 服务端重启并发送系统通知 `All your background tasks have been stopped due to server restart`，此前挂在后台守护任务 `task-1883` 下的旧 `PID 14984` 随宿主重启自然退出（**本轮审计全程未执行任何 `Stop-Process`/`taskkill`/重启操作**）。
- **当前最新五项状态（2026-12-16 22:22 复查）**：
  - `PROCESS_ALIVE`: **`FALSE`**（`Get-Process -Id 14984` 无进程）
  - `PORT_LISTENING`: **`FALSE`**（`Get-NetTCPConnection -LocalPort 8080 -State Listen` 无监听）
  - `HTTP_HEALTHY`: **`FALSE`**（无监听服务）
  - `ROUTES_COMPATIBLE`: **`FALSE`**
  - `RUNNING_CODE_VERSION_VERIFIED`: **`FALSE`**（Live `:8080` 兼容性仍严格标 **`NOT_VERIFIED`**，未擅自拉起新进程）
