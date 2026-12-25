# AegisForge System Architecture & Production Evolution Blueprint

> **Version**: `v1.2.0-verified` · **Scope**: Deterministic AI Agent Harness × Shared Combat/Simulation Kernel × UE 5.9 Editor Toolchain × Automated Evaluation (`GameBench v1.0`)

---

## 1. Architectural Philosophy

Game production pipelines impose strict engineering constraints that naive single-loop LLM agents violate: binary assets (`.umap`/`.uasset`) cannot be text-merged once corrupted, unbounded token retries cause runaway costs, and non-deterministic playtest scripts obscure true balance regressions.

**AegisForge** enforces a **Fail-Closed Deterministic Control Plane** around LLM capabilities:
1. **Zero-LLM Security & Structural Gates First**: File-path checks, AST sandboxing, texture alpha/gamut QA, and schema bounds run in pure deterministic Python (`0` LLM tokens, `100%` reproducible).
2. **Single-Source Combat Truth**: The exact same pure-Python Wu-Xing Sword Forge combat kernel (`apps/liaozhai_combat_kernel/`) drives both the headless **400-run Paired CRN Monte Carlo simulator** and the live **UE 5.9 `1600×900` PIE runtime**.
3. **Physical-Evidence Reconciliation**: Crashes or timeouts during LLM calls or release publishing transition into explicit holding states (`UNKNOWN_PENDING_RECONCILIATION`, `BILLING_UNKNOWN_HELD`) rather than blind retries.

---

## 2. Layered Control-Plane Topology

```mermaid
flowchart TB
    subgraph ControlPlane["1. Deterministic Agent Harness (apps/forge_harness)"]
        SG["SecurityGuard (SEC-01..10 Zero-LLM Fail-Closed)"]
        SS["SQLiteHarnessStateStore (7 Tables · WAL · BEGIN IMMEDIATE)"]
        MR["ThreeTierModelRouter (70/25/5 Tiering · $0.50 Hard Breaker)"]
        ISO["WorktreeTransaction + FileLockGuard v2 + ControlledWriteGuard"]
        HITL["HITLGateController (3 Hard Approval Gates)"]
    end

    subgraph AgentsAndEval["2. Agentic Pipelines & Evaluation (apps/forge_backend & evals)"]
        BA["BalancePatchProposal + 6-Code Validator + Reflexion Loop"]
        EV["OpenEvolve Heuristic Mutator (AST Whitelist + Pareto Frontier)"]
        GB["AegisForge-GameBench v1.0 (40 Tasks · Strict pass^3)"]
    end

    subgraph SharedKernel["3. Shared Game & Simulation Core"]
        CK["Liaozhai Combat Kernel (4-Slot x 5-Spirit Sword Forge)"]
        CRN["Paired CRN Monte Carlo Engine (8 Bots x 50 Seeds = 400 Runs)"]
    end

    subgraph EngineAndQA["4. UE 5.9 Editor Toolchain & Automated QA"]
        L_CE["UnrealEditor-Cmd Headless (Layer C) & 1600x900 Live PIE (Layer D/E)"]
        AQA["60/60 UE Asset Rule Validator + 57/57 Zero-LLM Ink Texture QA"]
        VQA["12-Fault SSIM Visual Regression Gate (77.9 ms/frame) + Brain Monitor"]
    end

    SG --> SS --> MR --> ISO
    ISO --> BA --> CK
    EV --> CK
    CK --> CRN --> HITL
    HITL --> L_CE --> AQA --> VQA
    GB -.-> BA
```

---

## 3. State Machine & Dual-Bucket Budget Ledger (`state_store.py`)

`SQLiteHarnessStateStore` operates under `PRAGMA journal_mode=WAL`, `synchronous=FULL`, and explicit `BEGIN IMMEDIATE` write transactions across **7 normalized tables**:
- `requests` & `state_transition_audit`: Enforces `ALLOWED_REQUEST_TRANSITIONS` (`RECEIVED → PENDING_APPROVAL → APPROVED → IN_PROGRESS → SUCCEEDED / RETRYABLE_FAILURE / TERMINAL_FAILURE / UNKNOWN_PENDING_RECONCILIATION → RECONCILED_*`).
- `execution_leases`: Pairs PID with Windows `FILETIME` process creation timestamp (`OpenProcess` + `GetProcessTimes`) to prevent PID-reuse stale-lock theft; `ERROR_ACCESS_DENIED (5)` conservatively resolves to `UNKNOWN`, never `DEAD`.
- `budget_ledgers` & `budget_reservations`: Atomically reserves estimated cost across both **Task** (`<= $0.50`) and **Global** buckets *before* network dispatch. Interrupted calls enter `BILLING_UNKNOWN_HELD` until operator/ledger reconciliation.
- `hitl_gates` & `release_operations`: Ensures `active_release.json`, `manifest.json`, SHA-256 artifact digests, and `release_audit.jsonl` close atomically or roll back cleanly.

---

## 4. Production Evolution Blueprint (Decoupling UE5 Layer F Shipping Builds)

In the current `v1.2.0-verified` R&D vertical slice, Win64 Shipping `.exe` packaging (`Layer F`) is intentionally marked `BLOCKED` (`SEC-10`) because the Zero-C++ prototype runs combat directly inside UE 5.9's `PythonScriptPlugin` and `ModelContextProtocol` (`UncookedOnly` editor modules).

When transitioning from an **R&D Studio Prototype** to a **Commercial Shipping Title**, the architecture decouples cleanly along two industrial paths without rewriting the Harness:

```mermaid
flowchart LR
    subgraph EditorCI["Editor & CI/CD Pipeline (Python Stays Here)"]
        H["AegisForge Agent Harness + 400-Run Paired CRN Gate"]
        UEPy["UE 5.9 Editor (MCP + PythonScriptPlugin + Asset Validator)"]
    end

    subgraph Artifact["Immutable Release Contract"]
        DT["Signed JSON / UE DataTable & PrimaryDataAsset"]
    end

    subgraph ShippingClient["Win64 / Console Shipping Client (Zero Editor Plugins)"]
        CPP["C++ UGameplaySubsystem Combat Runtime (Cooked Native)"]
        Sidecar["Optional Out-of-Process AI Sidecar / Cloud Gateway (gRPC / HTTP)"]
    end

    H --> UEPy --> DT --> CPP
    CPP <-->|"Stateless Action/State DTO"| Sidecar
```

1. **Path A — Data-Driven Native Runtime (For Designer Distribution & Offline Play)**:
   - Keep the entire Python Agent Harness, Paired CRN simulator, and asset QA pipeline inside **Editor & CI/CD** (where `PythonScriptPlugin` belongs).
   - Export verified candidate releases as immutable `DataTable` / JSON bundles consumed by a lightweight cooked **C++ `UGameplaySubsystem`** (or UnLua / Puerts TypeScript runtime), allowing standard `Win64 Shipping` builds with zero editor plugin dependencies.
2. **Path B — Out-of-Process Sidecar / Cloud Inference (For Live AI Director & Dynamic NPCs)**:
   - If runtime LLM/Agent inference (e.g., `roguelike_director.py`) is required in shipped builds, run the Python service as an isolated sidecar or cloud microservice communicating over HTTP/WebSocket DTOs so the UE GameThread never blocks on inference latency.

> **Full C++20 Shipping Blueprint**: See [`docs/design/UE5_CPP_SHIPPING_MIGRATION_BLUEPRINT.md`](docs/design/UE5_CPP_SHIPPING_MIGRATION_BLUEPRINT.md) for the concrete `UGameInstanceSubsystem` header/API contract, `DataTable` / `PrimaryDataAsset` immutable export schema, and `Sidecar` DTO boundary.
