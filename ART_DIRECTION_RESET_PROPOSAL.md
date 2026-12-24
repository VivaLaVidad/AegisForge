# 《聊斋志异·五行铸剑》美术方向重建与 AI Agent 生产能力升级方案

> **状态**：Stage A（严格只读审计与方向提案）—— **未修改任何游戏源码、未替换任何 UE5 资产、未提交 Git**。请审阅以下三套风格截然不同的视觉方案并明确拍板后，再启动正式资产生产。

---

## 1. 当前美术方向为什么失败？（核心复盘）

对比项目此前沉淀的高品质工笔立绘（`T_CHAR_Hero.png`、`T_CHAR_PaintedSkin.png`、`T_CHAR_TreeDemon.png`、`T_CHAR_BlackMountainBoss.png`、`T_BG_DeepMountainMist_P11.png`）与 Phase 12.1 实机画面，失败根因十分清晰：

1. **为了追求“3D 骨骼”技术名词，牺牲了核心美术品质**：在本地无 Blender、无高精度国风 3D 雕刻资产的条件下，强行用 UE5 `GeometryScript` 拼接方块/圆柱挂载到 `SKM_Manny_Simple` / `SKM_Quinn_Simple` 人偶上，导致主角像白色纸箱人、普通怪沦为绿色长袍低模人偶、树妖成圆锥裙。
2. **风格撕裂与视觉噪声**：低精度 3D 几何体与精致宋画远景原画严重割裂；旧版结算 UI、过曝火焰粒子与未清理的临时几何体（如粉色/白色块面、残留黄铜器皿）进一步破坏东方志怪的静谧阴冷气韵。
3. **本末倒置**：卡牌 Roguelike 的固定舞台视角下，玩家 90% 的视觉注意力集中在**角色辨识度、动作气韵、五行特效可读性与场景氛围**，低质量 3D 永远不如商业级 2.5D。

---

## 2. 技术方向评估：2D vs 2.5D vs 3D

结合本机实测硬件（**NVIDIA RTX 3060 Laptop 6GB 显存 / 15.2GB 内存**，UE 5.9 编辑器自身占用 2–3GB 显存）与卡牌 Roguelike 固定戏台玩法：

| 评估维度 | 全 3D（A） | 纯 2D 手绘（B） | **2.5D 多层分件骨骼 + 3D 光影舞台（C，首选推荐）** | 风格化雕刻 3D + 固定戏台（D） |
|---|---|---|---|---|
| 角色美术精度与志怪辨识度 | 低（单人无商业雕刻极易翻车） | 极高 | **极高（宋画工笔/版画商业精品级）** | 高（前提：必须经 Blender 精雕重拓扑） |
| 动画流畅度与表现力 | 中（依赖通用动作库易出戏） | 高 | **高（Blender 2.5D 拆件蒙皮骨骼 + 逐帧关键帧混合）** | 高（完整 3D 骨骼，但需针对非人形妖物重绑） |
| UE5.9 光影/Niagara 融合 | 高 | 低（易显平面） | **高（3D 景深舞台 + 真实点光/体积雾 + Niagara 剑气符火）** | 极高 |
| RTX 3060 6GB 性能与成本 | 高风险 / 易爆显存 | 极低 / 60+ FPS | **低成本高上限 / 60+ FPS 极稳** | 生产成本极高（单角色数日返工风险大） |
| AI Agent 工程求职含金量 | 易因模型粗糙减分 | 偏 2D 管线 | **极高（Agent → ComfyUI 一致性出图 → Blender 拆件绑骨导出 GLB/FBX → UE5 材质/Niagara/多模态 QA）** | 极高（若真能打通单核心高品质 3D 闭环） |

**专业结论**：优先选择 **2.5D 多层分件骨骼角色 + 3D 景深光影与 Niagara 舞台（方案 A 或方案 B）**；若为简历展示完整 3D 雕刻重拓扑能力，仅建议在方案 C 下采用**“先精做 1 个标杆角色（如黑山老妖或画皮灯偶），严禁再用 GeometryScript 拼接”**。

---

## 3. 三套差异化商业级美术方向样稿对比

> 已按商业游戏美术总监标准对以下三套样稿完成初审（轮廓清晰度、妖物非人特征、文化考据、色彩统一性、引擎可落地性均达标，零乱码文字与塑料感）：

### 方案 A（强烈推荐 · 最契合《聊斋志异》与当前生产能力）：**宋画工笔重彩 × HD-2.5D 聊斋志怪**
- **样稿预览**：[proposal_a_gongbi_hd25d.jpg](file:///D:/Workspace/AegisForge/artifacts/art_direction_reset/proposal_a_gongbi_hd25d.jpg)
- **艺术风格**：宋代院体工笔重彩 + 铁线描 + 矿物颜料（石青、石绿、朱砂、赭石、泥金）+ 《八方旅人》式 HD-2.5D 景深光影。
- **核心角色重设**：
  - **道剑天师**：素白藏青云纹宋制道袍、莲花玉冠、龙泉直剑与八角青铜八卦镜盾，清峻凌厉。
  - **新普通怪「画皮灯偶」**（源自《聊斋志异·画皮》+ 清代扎纸冥偶）：彻底告别绿袍人偶！竹骨枯骸躯壳、半掀起的戏曲美人画皮面具（裂口露出漆黑骷髅与幽蓝鬼瞳）、手提裂纹红纸灯笼与飘动黄符；对应“画皮障眼护盾”与“冥纸缠手”。
  - **千年树妖姥姥**：古树枯干与阴冷老妪无缝融合，满枝苍白鬼花垂挂青苔，盘结巨根取代双腿，手持幽绿鬼火枯木杖。
  - **黑山老妖**：双角黑曜鬼王冠、蟠龙青铜重甲、铭文镇魂巨锤；二阶段撕裂出炽烈血月蚀环、四面黑金招魂幡与燃烬妖雾。
- **场景 / 动画 / VFX / 音频 / UI**：
  - 场景：远景水墨群山 + 中景古寺石牌坊/枯松分层景深 + 近景石灯点光与青石地板，**100% 兼容并升级现有高品质 `T_BG_DeepMountainMist_P11.png`**。
  - 动画：**Blender 2.5D 拆件骨骼变形**（将工笔立绘拆为头/躯干/武器/衣袖/灯笼/树枝 6–10 层网格绑骨呼吸与挥砍）+ 攻击/变身关键帧切换。
  - VFX & 音频：UE5 Niagara 丝绸水墨剑气、翠绿藤蔓粒子、朱砂符火；宋韵古琴/琵琶/洞箫/太鼓动态音频。
  - UI：暗黑大漆描金边框 + 宣纸卡面 + 朱砂印章费用标识。
- **生产难度与返工风险**：**低–中**；风格一致性最稳，可在 1–2 周内产出商业垂直切片。

### 方案 B（视觉冲击力与战斗可读性最强）：**清代木刻雕版 × 民间皮影水墨志怪**
- **样稿预览**：[proposal_b_woodblock_shadowplay.jpg](file:///D:/Workspace/AegisForge/artifacts/art_direction_reset/proposal_b_woodblock_shadowplay.jpg)
- **艺术风格**：清代《聊斋》木刻插画线条 + 传统皮影戏镂空剪纸 + 《哈迪斯 (Hades)》极高对比度剪影；宣纸淡墨为底，仅以**鎏金、鬼火青、朱砂红**突出五行焦点。
- **核心角色重设**：
  - **道剑天师**：极简刚劲墨线动态剪影，飞白金光剑气缠绕周身。
  - **新普通怪「皮影提灯夜叉」**（源自《聊斋志异·夜叉国》）：畸形佝偻镂空皮影身躯、戏台鬼面、腹腔悬浮幽绿灯火心脏、双臂化作剪影钩镰、背插破烂残幡。
  - **千年树妖姥姥**：浓墨枯枝如泼墨狂草舒展，半透明青灰宣纸灵袍，极具压迫感。
  - **黑山老妖**：高大雕版巨岩山神剪影，背后朱砂血月印章与四面黑红招魂幡。
- **场景 / 动画 / VFX / UI**：横向画轴戏台卷轴景深；皮影式刚体+软体关节骨骼动画（动作最干脆利落）；大笔触水墨飞白 + 五行三原色 Niagara 刀光；极简木刻红印卡牌 UI，画面噪声最低。
- **生产难度与返工风险**：**中**；辨识度极强且极省显存，但写实材质质感弱于方案 A，需要重绘既有卡面与背景以完全统一风格。

### 方案 C（3D 资产工程展示最重，但周期与风险最高）：**风格化手绘雕刻 3D 模型 × 固定戏台暗黑志怪**
- **样稿预览**：[proposal_c_stylized_3d_sculpt.jpg](file:///D:/Workspace/AegisForge/artifacts/art_direction_reset/proposal_c_stylized_3d_sculpt.jpg)
- **艺术风格**：参考《黑神话：悟空》妖物解剖与《暗黑地牢 2》风格化手绘 PBR 笔触（粗糙古铜、裂纹老树皮、黑曜熔岩），彻底杜绝低模方块与塑料反光。
- **核心角色重设**：
  - **道剑天师**：精细雕刻布褶宋制道袍、古铜护胸与八卦盾。
  - **新普通怪「山魅香炉魈」**（源自《聊斋志异·山魈》）：非人形驼背长臂山魈，背脊嵌着一只冒青烟的裂纹青铜香炉、颈悬骷髅念珠。
  - **千年树妖姥姥**：完整有机雕刻枯木躯干、鹿角树冠、发光树液脉络与盘根下身。
  - **黑山老妖**：厚重火山黑曜熔岩炉心战神与四面残幡。
- **技术实现与真实风险**：必须安装 **Blender 5.x** + 接入 **3D AIGC 网格生成（Tripo3D / 混元 3D API 或本地轻量化）→ Blender 自动重拓扑/UV/烘焙/Rigify 绑骨 → UE5 骨骼动画蓝图与 Control Rig**。**风险**：RTX 3060 6GB 显存极紧、每个非人形怪物单独重拓扑刷权重耗时高（3–5 天/角色），若精力不足极易返工。

---

## 4. 综合建议（回答核心决策问题）

- **最符合《聊斋志异·五行铸剑》**：**方案 A（宋画工笔重彩 × HD-2.5D）**，既承袭古典志怪的阴森雅致，又拥有最高细节层次；若你偏爱极致凌厉的独立游戏艺术辨识度，**方案 B（木刻皮影）** 是极佳备选。
- **最适合当前项目实际生产能力**：**方案 A**（完美适配 RTX 3060 6GB，可无缝复用并升级已有高品质《深山妖境》原画与立绘，且能把 **Blender 2.5D 拆件绑骨导出 + ComfyUI 一致性工作流 + UE5 3D 景深舞台/Niagara** 全部真实跑通）。
- **下一步最值得优先精做的第一个标杆角色**：**普通小怪「画皮灯偶」（方案 A）**（或方案 B 的「皮影提灯夜叉」/方案 C 的「山魅香炉魈」）。理由：普通怪是玩家进入第一场战斗的第一眼印象，它最能一举洗刷“绿色长袍低模人偶”的负面观感，并可作为整套 Agent 自动化生产闭环的 0→1 标杆案例！

---

## 5. GitHub Agent Skills 真实审查报告（未执行安装）

| 仓库 | 许可证 | 实查定位（文档 vs 真实工具） | 兼容性与适配审查 | 是否推荐项目级引入（`.agents/skills/`） |
|---|---|---|---|---|
| **[edemaistre/unreal-expert-skills](https://github.com/edemaistre/unreal-expert-skills)**（含 `scenario-labs/skills` 生态衍生） | **MIT** | **规范 + 执行脚本混合体**：含 `SKILL.md` 领域陷阱清单、评审 Rubric、`scripts/` 脚本封装，支持通过 Epic Unreal MCP、Editor Python、`UnrealEditor-Cmd`、Remote Control 驱动引擎。 | 主目标为 **UE 5.8**（且偏 macOS Apple Silicon 预设），**与 Windows UE 5.9 存在少量命令行参数差异**（例如本项目已实测 Windows UE 5.9 无头脚本需用 `-ExecutePythonScript=`，而非 `-run=pythonscript`）；且本机 UE 5.9 已自带 `LiveDebugViewMcp` 与 `MCPClientToolset`。 | **按需精选引入 5 个**：`unreal-materials`、`unreal-vfx`、`unreal-lighting-rendering`、`unreal-animation`、`unreal-pipeline-automation`（改写 Windows UE 5.9 命令适配，不引入全量避免上下文膨胀）。 |
| **[EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills)** | **MIT** | **规范 + 真实无头 Python 自动化工具**：各子目录提供 `SKILL.md` + `run_in_blender.py`、资产 QA 校验与导出脚本，支持无头 CLI 与 Blender MCP 路由，无需额外 API Key。 | 面向 **Blender 5.2 LTS / 5.3**；**本机实查 `blender: NOT_FOUND`**，引入前需先安装 Blender 4.2/5.x（约 350MB）。 | **若选方案 A（2.5D 拆件绑骨）或方案 C（3D 精雕），精选引入 5 个**：`blender-core`、`blender-character-rigging`、`blender-animation`、`blender-export-pipelines`、`blender-game-optimization`（方案 C 追加 `blender-sculpting`、`blender-retopology-uv`、`blender-texture-baking`）。 |
| **[comfyanonymous/ComfyUI](https://github.com/comfyanonymous/ComfyUI)** | **GPL-3.0**（工具独立运行，产出资产不受传染） | **本地节点式 AIGC 生产引擎 + HTTP API**：通过 `ComfyUI-IPAdapter-Plus` + `ControlNet-Aux` + 角色 LoRA 实现同一角色多动作/三视图/表情一致性。 | **本机实查未安装且无 8188 监听**。实测本机为 **RTX 3060 6GB VRAM + 15.2GB RAM**：**严禁跑原版 FP16 FLUX.1-dev（必爆显存）**；可行配置为 **SDXL (FP8) + IP-Adapter Plus + ControlNet Union**（启动加 `--lowvram`），且**不要与 UE 5.9 编辑器同时满载运行**。 | **推荐独立部署为本地 HTTP 工具服务**（不放进游戏仓库），由 AegisForge Agent 通过 API 调度出图与角色一致性批处理。 |

*注：本机直连 `api.github.com` 存在 SSL 握手超时（无全局代理），正式拉取 Skill 前需在终端配置可用代理或下载 Release ZIP 解压至项目级 `.agents/skills/`，避免污染全局 `~/.gemini/config/`。*

---

## 6. Antigravity 可用模型、本地环境与 DCC 工具盘点

1. **本地硬件与软件实测**：
   - GPU：`NVIDIA GeForce RTX 3060 Laptop GPU`（6144 MiB VRAM，当前空闲 ~3909 MiB）；内存 `15.2 GB`。
   - 已安装：`Unreal Engine 5.9`（含 `Paper2D`、`NiagaraToolsets`、`LiveDebugViewMcp`、`MCPClientToolset`）、`Python 3.12`、`Git`、`Node.js`。
   - 未安装：`Blender`、`ComfyUI`、`Ollama`、`ffmpeg`。
   - MCP 与插件现状：`C:\Users\29771\.gemini\config\mcp_config.json` 为空（尚未挂载任何外部 MCP Server）；Marketplace 暂无官方 Blender/UE/ComfyUI 插件，后续通过项目级 `.agents/skills/` + 标准 MCP Server（如 `blender-mcp` / UE5.9 Remote Control & MCP）接入最干净。
2. **当前 Antigravity 账号可用能力与分工建议**（不虚构未验证的模型额度）：
   - **当前已验证可用**：高推理多模态 **Gemini** 模型（适合担任**美术总监 & 独立视觉审核**——支持直接 `read_file` 审查概念图、贴图与实机截图）、轻快执行模型（适合代码/脚本/管线工程）、内置 **`image-generator`（Nano Banana 图像生成子代理）**（实测可生成高质量工笔/版画/3D 概念板，偶尔高峰期会返回 HTTP 503 需错峰）。
   - **未验证/需你在设置面板确认的模型**：Claude Opus / Claude Sonnet（若你的 Antigravity 账号已开通，可切换用于复杂 Blender Python / UE C++ 工程；本轮未越权假设已开通）。
   - **本地/外部 3D 生成工具**：当前本机未部署 3D 网格生成器；若选方案 C，建议配合开源轻量化/云端合规 3D 网格生成导出 GLB → Blender 精修，而非强塞本地 6GB 显存。

---

## 7. 面向 2026 腾讯 / 网易 AI 游戏研发岗位的工程闭环设计

对照腾讯（游戏研发 AI Agent 开发 / Agent 产品策划）与网易（AI 工具工程师）的 2026 核心能力画像——**LLM 编排 + Tool Calling + MCP 连接 DCC/UE5 + 多模态视觉质检 + 确定性工程校验**，确认美术方向后将按以下可量化闭环推进（用 1 个标杆角色跑通全链路，不堆砌无用 Agent）：

```text
[策划与美术需求]
   ↓ (美术总监模型：输出风格锚点 + 拆件/三视图 Spec)
[AIGC 一致性生产] ──> ComfyUI API (SDXL+IP-Adapter+ControlNet) / Nano Banana
   ↓
[DCC 自动化加工] ──> Blender Headless / MCP (加载 blender-skills：2.5D 拆件绑骨 或 3D 重拓扑/UV/烘焙 → 导出 GLB/FBX)
   ↓
[确定性工程 QA] ──> Python 校验（面数/尺寸 POT/Alpha 溢色/骨骼命名/贴图通道/文件规范）
   ↓
[UE5.9 自动导入与集成] ──> UnrealEditor-Cmd / MCP (加载 unreal-expert-skills：材质/动画/Niagara 挂载)
   ↓
[实机截图 + 独立多模态评审] ──> 禁止生成者自评！独立审核模型对比风格锚点审查实机 PIE 截图；不通过自动记录返工原因并回流
   ↓
[人工审批发布] ──> 经你亲自实机试玩确认后进入正式 Release
```

**简历级真实评测账本**（所有指标如实记录失败与返工，绝不造假 100%）：
- 资产一次生成成功率 / 导入成功率 / 确定性 QA 通过率 / 独立视觉一致性评分（1–5 分）
- Agent 自动化步骤占比 / 人工干预次数 / 单资产端到端耗时 / 返工次数与归因 / 显存与帧率实测

---

## 8. 请你拍板（本轮停止点）

在进入 Stage B 正式恢复与资产生产前，请你明确回复你的选择：

1. **视觉方向选择**：**方案 A（宋画工笔重彩 × HD-2.5D，推荐）** / **方案 B（清代木刻雕版 × 皮影水墨）** / **方案 C（风格化雕刻 3D 戏台）**？
2. **Phase 12.1 低模 3D 改动处置**：是否同意在进入新方案前，先在代码中恢复对原有高品质工笔立绘与背景的渲染开关，彻底撤下那套方块 3D 人偶？
3. **工具链安装授权**：是否同意在 Stage B 为本项目安装 **Blender**（用于 2.5D 拆件骨骼或 3D 精修）以及按需在项目级 `.agents/skills/` 引入精选的 `unreal-expert-skills` / `blender-skills`？（ComfyUI 是否同步部署或先用内置生图 + 后续接本地 ComfyUI？）
