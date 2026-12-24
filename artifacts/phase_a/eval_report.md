# Phase A LLM Guardrail Eval Report (`provider=openai_compatible`)

| 指标 | 数值 |
| :--- | :---: |
| 总用例数 | 24 |
| Pass@1 (首次合法率) | 37.5% |
| Pass@3 (反思自愈后最终合法率) | 66.7% |
| Adversarial Interception Rate | 68.8% |
| Fallback Trigger Rate | 33.3% |
| Latency P50 / P95 (ms) | 28100.57 / 43953.67 |
| Avg Prompt / Completion Tokens | 955.54 / 3340.42 |
