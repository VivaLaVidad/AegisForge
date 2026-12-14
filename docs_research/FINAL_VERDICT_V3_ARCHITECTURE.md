# AegisForge V3.0 ·《裂隙契约（Rift Echoes / Pactbreaker）》最终技术审判与落地总纲

> **综合来源**：7 份 2026 年末 Deep Research 深度调研报告（约 200 页一手资料） × 本机实机硬件/UE 5.9 目录硬核校验（2026-12-13）  
> **硬件实测基线**：`AMD Ryzen 7 6800H (Zen 3+, 8C/16T, AVX2 无 VNNI)` | `RTX 3060 Laptop 6GB` | `15.2 GB RAM` | `C:\ 8.83 GB` | `D:\ 103.57 GB` | **无 Visual Studio / MSVC（纯免编译路线）**  
> **已安装引擎实测**：`D:\Epic Games\UE_5.9`（原生含 `ModelContextProtocol`、`ToolsetRegistry`、`AllToolsets`、`EditorToolset`、`StateTreeToolset`、`SceneCaptureToolset`、`SlateInspectorToolset`、`PerfToolset`、`LiveDebugViewMcp`、`AIAssistant`、`PythonScriptPlugin`、`RemoteControl`、`GeometryScripting`）  
> **已有代码基线**：Week 1 + Week 2 全部完成并通过 **`122 passed in 31.18s`**

---

## 一、最终裁决：五条不可动摇的架构铁律

### 铁律 1：产品与求职双赢架构 —— “一核双端”
用 **1 套生产级 Python 工业内核**（已通过 122 测的 FastAPI + LangGraph + ConfigValidator + SimCore + Hybrid RAG + 4 层记忆 + MCP Governance）同时驱动两个分工极度明确的前端：
1. **UE 5.9 实机工业桥接端（专攻大厂 40k–65k+ 最值钱的 20% 黄金交集，零 C++ 编译！）**：
   - **纯蓝图 + Python + 原生预编译插件模式**（因本机无 MSVC 且 C 盘仅剩 8.83 GB，所有含 Runtime 模块的编辑器插件在 `.uproject` 中强制加 `"TargetAllowList": ["Editor"]`，免 VS 即可启动、运行 PIE 与无编译器打包）。
   - **原生 Unreal MCP（`127.0.0.1:8000/mcp`）+ Remote Control（`127.0.0.1:30010`）双通道**：
     - 保持 `bEnableToolSearch=True`（避开 830 工具 ~44k Token 上下文税），并在 `Plugins/AegisForgeTools/Content/Python/` 注册精简自定义 `AegisForgeToolset`（白盒箱庭生成、DataTable 导出-合并-回填热更新、场景语义图单次聚合导出、`ScopedEditorTransaction` 一键 Ctrl+Z 原子回滚）。
     - **严防端口冲突**：UE 5.9 原生 MCP 占 `8000`，UE 5.9 Remote Control 占 `30010`，我们的 **ForgeHub FastAPI 统一改绑 `127.0.0.1:8080`**！
   - **UE 5.9 3D 微缩箱庭 + StateTree 快慢双脑演示场景**：
     - 渲染采用报告 3 实证最优的 **轻量化延迟渲染（Lightweight Deferred）**：禁用 Lumen/Nanite/VSM/MegaLights/Substrate/HWRT，`32-bit SceneColor + FXAA/SMAA`，单级联 `2048px CSM`，`r.Streaming.PoolSize=768`，峰值显存压在 **`1.61 GB < 2.2 GB`**、稳跑 60–120 FPS；使用免费 CC0/Fab 低模（KayKit / Quaternius）+ 暖金主光/冷青补光，**绝不在复杂 Shader 和重资产美术上失焦**！
2. **纯文本 Web 5×7 箱庭战棋可玩端（PixiJS/Canvas + TypeScript/HTML，专攻“真好玩 + 60 秒黄金体验 + 100% AI 全自动迭代”）**：
   - 承载完整可上手的 **“战 — 审 — 锻”** 闭环（5×7 离散棋盘、回合制/战术暂停吸收 0.8–1.3s 端云语音延迟、开局 60 秒秘密首局预设 `Rigged First Run`）。
   - 右侧内置 **开发者可观测性浮层**：实时呈现 System 1/2 路由命中、语音/LLM 分跳延迟、受限 DSL AST、100 局 CRN 仿真胜率收敛条、`Memory Redaction` 记忆擦除日志、单局 Token 成本与 6GB 显存监控。

### 铁律 2：核心玩法升级 —— “战 — 审 — 锻”黄金铁三角
- **战（方向 A 骨架）**：5×7 离散箱庭 + 2 名性格缺陷鲜明的 AI 队友（发条卫士·**阿枢** + 贪财嘴毒游侠·**灰鸦**）+ **Action-Grounded Speech（引擎先执行并回执，再驱动台词，根治嘴上救人身体舔包）** + 压力/记仇抗命状态机。
- **审（方向 B 血肉）**：战后进入奇遇审讯室，引擎基于**本层真实战斗日志**确定性生成不可篡改 `TruthGraph.json`（含 2 条可验证破绽），引入 **置信度门控信念（Confidence-Gated Belief）** 与 **括号越狱免疫**，亮证拆穿骗子夺取“空白契约胚胎”。
- **锻（方向 C 王牌）**：拿到胚胎进入**言灵锻炉**，玩家口述一句话定义新遗物规则 → **静态预编译白名单 DSL JSON Schema（15–20 个高正交原语，绝不生成任意可执行代码）** → 已有 **4 层防永动机图环校验** → **100 局 CRN 配对无头 SimCore 亚秒级平衡仿真** → 超出 `+25%` 胜率红线自动等比缩放并施加暗黑“契约反噬” → 当场热注入背包与 UE 5.9 DataTable！

### 铁律 3：Ryzen 7 6800H 零显存纯 CPU 双轨双向语音流水线（`0 MiB VRAM`）
放弃会切碎长句的单轨极短 VAD，采用报告 4 实证最优的 **无阻塞三线程双轨并行架构**（`sounddevice` + Windows 11 `WASAPI exclusive=False, auto_convert=True` + 无锁 `SimpleQueue` + `os.add_dll_directory()` 防 `System32\onnxruntime.dll` 劫持）：
- **快轨（急救抢断，`kws_threads=1`）**：`sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20`（`chunk-8 INT8`, `num_trailing_blanks=0`, 严禁前置阻塞 VAD）+ 单字“停”静音突增 RMS 门控 + 命中后 `0.35s` 慢轨冷却抑制。双音节词（“快闪/停手/别打”）话中前缀触发体感逼近 `0–80ms`。
- **慢轨（3–6s 战术长句，`vad_threads=1`, `asr_threads=2`，严控总线程 ≤4 防冲刷 6800H 16MB L3 缓存）**：`TEN VAD (16ms/256 samples)` 或 `Silero VAD (32ms/512 samples)` + `SenseVoice-Small INT8 (锁定 2024-07-17 普通话版, language="zh", use_itn=False)` + `HomophoneReplacer`（纠偏“左电柱/霜火瓮”）。
- **语音合成输出（`0 MiB VRAM`）**：本地 CPU `Kokoro-82M` / `Piper TTS` 流式合成，让阿枢和灰鸦真的能开口嘴毒回怼；配合 600–900ms 战棋立绘切入前摇自然消化 0.8–1.3s 端到端延迟。

### 铁律 4：补齐 40k–65k+ 大厂二面必杀的 4 项生产级硬指标
1. **OWASP ASI06 记忆擦除（Memory Redaction）与 LPCI 潜伏注入清洗**：借鉴 KRAFTON `PUBG Ally` 实证，任何触发越狱/违规拦截的玩家输入与被阻断回复，严禁写入短期摘要与 L1–L3 长期记忆，彻底切断自回归安全退化链。
2. **故障 Proxy 混沌注入与四级无感降级**：实装 503/5s 延迟故障注入开关，触发 `Circuit Breaker` 后自动切本地 `Ollama qwen3:4b / qwen3.5:4b` 或确定性策略树 + 填充音，角色零呆站。
3. **静态预编译约束解码压测 + 百万 DAU 成本账本 + 1 次 QLoRA SFT+DPO 真微调**：
   - 对比动态枚举 Schema（Grammar Stall）vs 静态预编译扁平 Schema（P95 TTFT 压降曲线）与字节一致 Prefix Caching（85%+ 命中率）百万 DAU 成本账本；
   - 用校验器 + 越狱库自动合成 1,500–2,000 条正负偏好对，花 ~50 元租 AutoDL 单卡跑通 1 次 `Qwen3-4B` **QLoRA SFT + DPO** 思维蒸馏与拒答微调，输出定量前后对比表，并导回本机 RTX 3060 6GB 离线实跑！
4. **50+ 用例双轨 Eval Harness（确定性硬校验 + 校准 LLM-as-a-Judge）**：
   - 严格执行：确定性代码前置判硬错 → 单维度二元锚定 + Evidence-Before-Verdict → 跨模型家族互评 + 成对换位去位置偏置 → 100 条人工盲标黄金集计算 `Cohen's κ > 0.6` → 输出 **CRN 配对仿真差值 + 覆盖率矩阵**。

### 铁律 5：避坑红线清单（来自 7 份报告交叉排雷）
- ❌ 严禁在 `DefaultEngine.ini` 中写 `URemoteControlSettings`（必须写入 `Config/DefaultRemoteControl.ini`）。
- ❌ 严禁使用已废弃的 `unreal.EditorLevelLibrary`（全部改用 `EditorActorSubsystem` / `LevelEditorSubsystem` / `UnrealEditorSubsystem` / `EditorAssetSubsystem`），保存资产必传 `only_if_is_dirty=False`。
- ❌ 严禁在 UE5 启用 `r.ForwardShading=True`（破坏 G-Buffer 且 4× MSAA 更吃显存），统一改用 **Lightweight Deferred + `DefaultScalability.ini` 锁池**。
- ❌ 严禁实时阻塞对话开启模型长思考（Thinking/Reasoning）模式（TTFT 会从 1s 飙升至 7–180s）。
- ❌ 严禁让 LLM 拥有金币/掉落/状态写库权或动态修改约束解码 Schema 枚举。

---

## 二、Week 3–5 最终执行路线图（收敛聚焦、周周出硬货）

| 周期 | 核心目标 | 关键交付物与验收红线 |
| :--- | :--- | :--- |
| **Week 3（当前立刻启动）**<br>UE 5.9 实机零编译桥接 + 言灵锻炉 DSL 内核 | 打通 **UE 5.9 原生 MCP / Python / Remote Control** + 升级后端支持 **言灵锻炉 DSL + CRN 配对仿真 + Memory Redaction** | 1. 可双击直接打开的 `RiftEchoes.uproject`（UE 5.9 免编译纯蓝图+Python 配置、`DefaultEngine.ini` 轻量延迟渲染、`DefaultRemoteControl.ini` 白名单、`DefaultScalability.ini` 锁 768MB 显存池）<br>2. 注册至 UE 5.9 `ToolsetRegistry` 的自定义 `AegisForgeToolset`（一键生成 5×7 箱庭白盒+4 机关、导出场景语义图、导出-合并-回填 DataTable、`ScopedEditorTransaction` 一键回滚）<br>3. 后端升级：18 个白名单原语 **言灵锻炉 DSL 编译器 + 100 局 CRN 实时平衡反噬** + **OWASP ASI06 Memory Redaction** + FastAPI 迁至 `:8080` + 故障 Proxy 降级开关 + **`pytest >= 150 passed`** |
| **Week 4**<br>5×7“战—审—锻”可玩游戏端 + 纯 CPU 零显存双向语音 | 做出**60 秒上手即上头**的可玩游戏客户端 + 接通真麦克风与队友语音回怼 + 同步联动 UE 5.9 3D 视口 | 1. 纯文本 Web 5×7 微缩箱庭战棋前端（“秘密首局预设”60 秒完整走通 战→审→锻，带右侧实时可观测性浮层）<br>2. Windows 11 `sherpa-onnx` 双轨零显存语音微服务（WASAPI + KWS chunk-8 + TEN/Silero VAD + SenseVoice INT8 + Kokoro/Piper TTS，`0 MiB VRAM`）<br>3. UE 5.9 `StateTree` 3D 发条队友原型联动（接收后端战术 JSON + Action-Grounded 回执） |
| **Week 5**<br>高薪封神收口（微调 + 压测 + 50 题 Eval + 3 分钟核弹 Demo） | 拿下 **40k–65k+ 大厂二面全套证据链**与双版本定制简历 | 1. AutoDL 单卡跑通 `Qwen3-4B` **QLoRA SFT+DPO** 微调对照表 + 导回本机 6GB 离线运行<br>2. 静态 vs 动态约束解码压测（P95 TTFT）+ Prefix Cache 百万 DAU 成本账本<br>3. 50+ 用例双轨 `Eval Harness`（含 100 条盲标 `Cohen's κ` 校准）<br>4. 3 分钟四幕黄金实机 Demo 录屏 + 两版高薪定制简历（引擎工具链版 / 智能 NPC 平台版） |
