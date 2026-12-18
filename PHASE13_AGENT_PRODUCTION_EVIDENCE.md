# Phase 13 — AI Agent 游戏资产生产全链路取证报告

- **目标资产**：「荒祠狐魅」（Ruined-Shrine Fox Spirit）从设定 → 16 帧多姿态资产 → 8 帧狐火 VFX → 8 条专属音频 → UE 5.9 材质编译 → 实机战斗接入与验证
- **完整机器可读溯源账本**：[agent_production_trace.json](file:///D:/Workspace/AegisForge/artifacts/phase13/agent_production_trace.json)

---

## 1. 真实 Agent 协作链路与工具调用记录

> **诚实声明**：本报告仅记录实际发生的子 Agent 调用、真实报错、真实返工与人工/脚本修复步骤，**不编造任何 API 费用、不虚构自动化率或省时比例**。

| 阶段 | 执行角色 / 脚本 | 子 Agent ID 或脚本路径 | 实际尝试 / 返工 | 真实问题与处置结果 |
|---|---|---|---|---|
| 1. 概念设定 | `Lead Concept Artist - Fox Spirit Bible` | `17325630-e5e5-4ce8-acb3-02f5f9759a79` | 1 次（0 返工） | 一次产出三视图+双表情+残灯+6 色板，视觉审校直接通过 |
| 2. 待机 4 帧 | `2D Sprite Animator - Fox Idle 4f Strip` | `decbbbc7-d8a6-4716-b214-216de7cba421` | 3 次（选 v2） | v1 第 2/4 帧遗失青铜铃；v2 保留全部古铃，F2 尾尖与 F3 古铃存在 5px 轻触，后由确定性算法切断分离 |
| 3. 观察蓄力 4 帧 | `2D Sprite Animator - Fox Observe Cast 4f Strip` | `219b3efd-0ad3-4aa7-afa5-516a0d56b1c2` | 1 次成功 + v2 遇 HTTP 503 停止 | 首版姿态递进完整；v2 重试触发服务端 503，按预算上限立即停试，由脚底基准缩放统一 F1 身高 |
| 4. 攻击狐火 4 帧 | `2D Sprite Animator - Fox Attack 4f Strip` | `2b14fee3-d504-4177-b2c6-64fe5046d00e` | 3 次（选 v3） | v3 给出宽白间距、蓄力低伏、狐火半月扑斩、双手推铃爆焰与收势残烟 4 帧完整动作 |
| 5. 受击/死亡 4 帧 | `2D Sprite Animator - Fox Hit Death 4f Strip` | `2c79990a-dab0-428c-97cc-8d4d410eac55` | 1 次成功 + v2 遇 HTTP 429 配额停止 | 首版 4 帧分离干净（受击后仰、捂胸踉跄、跪倒落铃、化烟消散）；v2 触发 `RESOURCE_EXHAUSTED (429)` 配额上限，立即停止重试，零浪费 |
| 6. 确定性切图/对齐/VFX | [phase13_build_fox_spirit_assets.py](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Tools/phase13_build_fox_spirit_assets.py) | 本地确定性 Python 管线 | 2 轮返工 | **视觉质检捕获 3 处真实缺陷并修复**：① 垂直切图裁断伸出青铜铃 → 改用 2D 连通域+测地分水岭归属与 F2/F3 铃锤 5px 桥接切断；② VFX 冲击波呈 5 瓣星形 → 重写为非对称水墨圆相笔触+斜向斩痕；③ 独立狐尾含黄符残留 → 改由透明 F00 干净提取 |
| 7. 专属音频合成 | [phase13_synthesize_fox_audio.py](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Tools/phase13_synthesize_fox_audio.py) | 本地声学物理建模脚本 | 1 次通过 | 8 条非谐青铜古铃/箫风/狐吟/狐火 WAV 全部 0 削波、7.5kHz 柔和高频滚降 |
| 8. UE 5.9 资产导入与着色器编译 | [phase13_import_ue5_assets.py](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Tools/phase13_import_ue5_assets.py) | `UnrealEditor-Cmd.exe` | 1 次修复 | 首次 `-nullrhi` 无法编译材质（UE 5.9 报错明确要求渲染器）→ 改用 `-AllowCommandletRendering`，`EXIT:0` 成功编译 3 套母材质 + 13 套 MI + 14 贴图 + 8 音频 |
| 9. UE 5.9 实机接入与视觉/音频 QA | [phase13_liaozhai_25d_stage.py](file:///D:/Workspace/AegisForge/ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python/aegis_tools/phase13_liaozhai_25d_stage.py) | 真实 D3D12 GUI PIE 验证 | 2 轮实机打磨 + 1 次音频修复 | ① 首轮实机截图捕获角色脚部偏高、蓄力青光过曝、旧黄色护盾线框环残留、铭牌右侧微挤边及 `_play_card` 拼写错误，全部逐一修复；② 审计 PIE 证据 JSON 捕获 `play_sound_2d`/`spawn_sound_2d` 下划线命名错误导致 `played_in_ue5=False`，立即修正为 UE 5.9 真实 API `play_sound2d`/`spawn_sound2d` 并二次实机复跑验证 **9/9 音频 `played_in_ue5=True`** |

---

## 2. 成本控制与模型配额纪律执行证据

1. **未并行轰炸多模型**：概念与每条动作带均采用单模型定向参考锚点（锁定首轮批准的概念设定图），动作条按 2 并发分批执行。
2. **明确重试止损**：`Observe v2` 遇 HTTP 503、`Hit/Death v2` 遇 HTTP 429 时立即停止无效重试，在已有高质量产出上通过确定性工程管线收口。
3. **资产确定性 QA + 视觉审校双闸门**：不因数值脚本报 `qa_passed: true` 就放行（第 1 轮数值 QA 报通过，但视觉审校立即抓出青铜铃被竖切与五瓣星冲击波并强制返工至 16/16 帧全部干净）。

---

## 3. 下一只妖物可复用能力与仍需人工把关的边界

### 可直接复用的工程资产（无需重写）
- **UE 5.9 渲染底座**：`M_Liaozhai_25D_GridAnim`、`M_Liaozhai_FoxFire_VFX`、`M_P13_MoonlitStageBG` 及完整 2.5D 分层舞台管理类 `Phase13Liaozhai25DStageManager`。
- **AIGC 资产后处理流水线**：`phase13_build_fox_spirit_assets.py` 的月白衣袍保护抠图、边缘去白污染、2D 连通域与脚底基准缩放对齐及暗底质检预览图生成器。
- **UE 5.9 批量导入编译脚本**：`phase13_import_ue5_assets.py`（`-AllowCommandletRendering` 无窗口编译）。
- **结构化战斗事件协议与实机 PIE 录屏驱动**：10 字段结构化事件流 + 串行化 1:1 `Shot showui` 实机验收与 GIF 生成管线。

### 仍需人工 / 美术总监介入的环节
- 角色设定方向与文化辨识度把关（防止 AI 漂移回二次元猫耳娘或廉价荧光配色）。
- AI 生成条带偶发的相邻帧边缘微触（如狐尾轻触古铃）需视检确认分离坐标。
- 新妖物专属技能 VFX 轨迹节奏与独立声学音色设计。
