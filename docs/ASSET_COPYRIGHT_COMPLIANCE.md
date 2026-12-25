# AegisForge（《聊斋志异·五行铸剑》）音频与美术资产商业版权合规审计表

> **审计基准**：严格对照 2026 游戏 AI 研发合规与商业分发风险清单，逐项核查本项目全部 BGM、SFX、UI/VFX 纹理与角色立绘的来源工具、协议边界与禁用项规避状态。

## 1. 全量资产版权与来源审计总表

| 资产类别 | 资产清单 / 数量 | 存储路径 | 制作与生成来源 | 协议 / 商业分发合规状态 | 备注与替代说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **背景音乐 (BGM)** | 3 首（`bgm_map_explore`、`bgm_combat_wuxing`、`bgm_boss_heishan`） | `ue5_rift_echoes/Content/Audio/BGM/` | Google Flow Music / Lyria 实验生成音轨（演示与个人作品集使用） | **作品集/演示合规**；若上线商业发售前需替换为自购商业买断曲库或自有编曲 | **严禁且零使用** ElevenLabs 普通订阅 AI 音乐（规避游戏分发额外商业授权雷区） |
| **战斗与交互音效 (SFX)** | 16 条触发事件（五声音阶出牌/破防/锻造/护盾/连击/终结剑诀等） | `ue5_rift_echoes/Content/Audio/` & 程序化合成管线 | 仓库内纯 Python DSP 确定性五声音阶波形合成脚本（`scripts/`） | **100% 自有确定性生成，无第三方版权负担，可直接商用** | 零依赖外部闭源付费音效库或受限 API |
| **宋代水墨 UI & 全五系 VFX & 堪舆图纹理** | **57 张** 4× 超采样 PNG → UE 5.9 `Texture2D`（`T_CardFrame_*`、`T_UI_*`、`T_Icon_*`、`T_VFX_*`） | `ue5_rift_echoes/RawAssets/UI/StudioInk/` → `/Game/UI/StudioInk/` | 仓库自研确定性程序化矢量烘焙脚本 `scripts/generate_d4_studio_ui_atlas.py`（Pillow + NumPy）；可选 `--provider recraft` 商用矢量 API | **100% 自有源码确定性烘焙，完全可商用**（`57/57` 通过白边与色域质检） | 字体调用系统内置中文字体仅作本地演示烘焙；商业发布前替换为 SIL OFL 开源思源宋体/霞鹜文楷 |
| **ComfyUI 版本化工作流模板** | 2 份（`song_ink_card_art_v1.api.json`、`wuxing_ui_icon_v1.api.json`） | `pipelines/comfy_workflows/` | 对齐官方 `Comfy-Org/comfy-mcp`（MIT/Apache）与 `comfy-cli --where cloud` 云端工作流规范 | **100% 合规开源工作流定义**（无本地违规权重随仓分发） | 明确禁止使用非商用 FLUX `[dev]` 权重自托管；云端路由选用商用许可底模 |
| **2.5D 舞台立绘与背景原画** | 英雄、狐魅、纸人、鬼将、黑山老妖、古刹背景 | `ue5_rift_echoes/Content/RiftTable/Textures/` | 项目前期原型美术资产与阶段性 AIGC 试验稿（仅限本地作品集/技术演示） | **作品集/技术演示使用**；若商业发行需按 `pipelines/comfy_workflows/` 商用管线或美术外包重制 | 已与确定性战斗内核及 57 张程序化 UI 纹理完全解耦，支持无痛热替换 |
| **3D 演示道具与地形资产** | 基础场景几何体与少量 Curated 开源低模（`KayKit_Curated/`） | `ue5_rift_echoes/RawAssets/KayKit_Curated/` | KayKit CC0 公共领域授权 + UE 5.9 基础内置几何体 | **CC0 / 引擎标准许可，合规无风险** | 已通过 `.gitignore` 排除完整第三方 `KayKit/` 仓库，避免嵌套 `.git` 污染 |

---

## 2. 2026 游戏 AI 三大高危版权/地域雷区零踩坑自证

| 风险项 | 风险原因 | AegisForge 本项目核查结论 |
| :--- | :--- | :---: |
| **ElevenLabs 普通订阅 AI 音乐** | 普通订阅条款不支持商业游戏分发，易触发额外商务授权纠纷 | **零使用 (PASS)** — 全部 SFX 为自有 DSP 合成，3 首 BGM 均不涉及 ElevenLabs |
| **Hunyuan3D-2.1 开源权重** | 存在欧美/韩国地域使用限制，不适合全球化发行流水线 | **零使用 (PASS)** — 全项目为 2.5D 零 C++ 水墨架构，未引入任何 Hunyuan3D 权重 |
| **FLUX `[dev]` 非商用权重自托管** | `[dev]` 权重仅限非商用研究，直接商用构成协议违约 | **零使用 (PASS)** — 本机 6GB 显存不托管任何扩散大模型；云端工作流模板已显式排除非商用 `[dev]` 权重 |

---

## 3. 开源组件许可合规摘要
- `ibrews/ue5-mcp` 模式借鉴：**MIT License**（仅借鉴 Read-before-Write 与单队列串行规范，零代码抄袭）
- `anthropics/skills` 渐进披露结构：**Apache-2.0**（`.agent/skills/*/SKILL.md`）
- `microsoft/playwright-mcp` 安全边界：**Apache-2.0**（走隔离轻量脚本并永久禁用 `browser_run_code_unsafe`）
- `langfuse/langfuse` OTel Export 规范：**MIT Core**（`GET /api/telemetry/export/otel`）
- `markiz2391/ue-asset-validator` & `algorithmicsuperintelligence/openevolve` 工程范式：**开源规则与帕累托思想对齐**（全量纯 Python 自主实现）
