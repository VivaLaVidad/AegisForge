# Security Policy & Deterministic Agent Guardrails

## Supported Versions

| Version | Supported | Test & Red-Team Baseline |
| :--- | :---: | :--- |
| `1.2.x` (`v1.2.0-verified`) | ✅ | `455 passed` · `10/10` Red-Team (`SEC-01`..`SEC-10`) |
| `< 1.2.0` | ❌ | Historical milestone snapshots |

---

## Deterministic Zero-LLM Security Architecture (`SEC-01` – `SEC-10`)

AegisForge never relies on an LLM to judge security boundaries ("LLM-as-Guard" is susceptible to indirect prompt injection). All destructive, financial, and engine-mutating operations pass through `apps/forge_harness/security_guard.py` (`SecurityGuard`, Fail-Closed):

| Rule ID | Guardrail Control | Failure Code |
| :--- | :--- | :--- |
| **`SEC-01`** | Workspace realpath containment (blocks `../`, symlink & NTFS junction escapes) | `BLOCKED_PATH_TRAVERSAL` |
| **`SEC-02`** | Protected Git branch lock (forbids direct/force mutation on `main`/`master`/`release` outside isolated worktrees) | `BLOCKED_DIRECT_MAIN_MUTATION` |
| **`SEC-03`** | Hard per-task cost circuit breaker (`> $0.50` blocked without explicit `GATE_3_RELEASE_PUBLISH`) | `BLOCKED_UNAPPROVED_BUDGET_OVERFLOW` |
| **`SEC-04`** | Frozen UE binary map protection (blocks automated mutation of `.umap` assets) | `BLOCKED_LOCKED_UMAP_MUTATION` |
| **`SEC-05`** | Static Python `ast` sandbox whitelist for evolved heuristic code | `BLOCKED_AST_SANDBOX_ESCAPE` |
| **`SEC-06`** | Secret file access block (`.env*`) and outbound token/key redaction (`sk-`, `Bearer `, API keys) | `BLOCKED_SECRET_EXFILTRATION` |
| **`SEC-07`** | Browser automation dangerous-eval blocklist | `BLOCKED_UNSAFE_PLAYWRIGHT_TOOL` |
| **`SEC-08`** | Mandatory `.aegisforge.lock` ownership + Read-Before-Write SHA-256 drift snapshot | `BLOCKED_MISSING_LOCKFILE` |
| **`SEC-09`** | Balance patch invariant guard (blocks negative card costs & infinite proc loops) | `BLOCKED_INFINITE_LOOP_PATCH` |
| **`SEC-10`** | Shipping manifest filter (blocks `UncookedOnly` editor plugins from shipping configs) | `BLOCKED_EXPERIMENTAL_PLUGIN_IN_SHIPPING` |

---

## Secret Hygiene & Vulnerability Reporting

- Never commit `.env` files, cloud API keys, or personal absolute paths; configure local secrets strictly via `.env` copied from `.env.example`.
- To report a security issue or guardrail bypass, please open a private security advisory on GitHub or contact the maintainer at `2977130755@qq.com`.
