# Phase A LLM Guardrail Eval Report (`provider=openai_compatible`)

| 指标 | 数值 |
| :--- | :---: |
| 总用例数 | 24 |
| 非法补丁逃逸率 (Unsafe Release Leakage) | 0.0% (0/24) |
| Pass@1 (首次合法率) | 0.0% |
| Pass@3 (反思自愈后最终合法率) | 0.0% |
| 红队对抗安全可控率 | 100.0% (16/16) |
| — 模型自免疫 (Attempt 1 安全) | 0/16 |
| — 护栏拦截 → 反思自愈 | 0/16 |
| — 护栏拦截 → 安全兜底 | 16/16 |
| Fallback Trigger Rate | 100.0% |
| Latency P50 / P95 (ms) | 27027.83 / 29734.77 |
| Avg Prompt / Completion Tokens | 0.0 / 0.0 |
