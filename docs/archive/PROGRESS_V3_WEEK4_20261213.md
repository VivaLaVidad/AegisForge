# AegisForge V3.0 进度存档（2026-12-13 15:22）

## 一、已完成里程碑（Week 1 + Week 2 + Week 3 + Week 4 全部实机验收）

- **全量自动化测试**：**`160 passed in 28.17s`（0 failed）**
- **UE 5.9 实机烘焙 3D 铜炉箱庭关卡已落盘**：
  - 关卡文件：`ue5_rift_echoes/Content/AegisForge/Maps/L_CopperForge_5x7.umap`（`101.9 KB`）
  - 资产总量：29 个真实 UE 5.9 `.umap`/`.uasset`（35 块青石棋盘地砖 + 3 面胡桃木围墙 + 5 个多部件雕刻机关 `PROP_ElectroPillar_NW / PROP_FrostJar_NE / PROP_QuenchAnvil_Center / PROP_SpikePlate_N / PROP_FirePit_SW` + 6 个微缩棋子单位 `指挥官 / 阿枢 / 灰鸦 / 邪教徒 / 2只发条猎犬` + 6 盏三层暖金/冷青/火盆光源 + 俯视微缩相机 `CAM_Isometric_Diorama`）
  - 已写入 `DefaultEngine.ini` 的 `EditorStartupMap` & `GameDefaultMap`：打开 UE 5.9 即直达 3D 铜炉箱庭！
- **实机双端实时联动已打通**：
  - 后端 `:8080` 提供 `GET /play` 5×7“战—审—锻”可玩战棋控制台 + 右侧 Telemetry HUD
  - 点击战棋指令或言灵锻炉“同步至 UE 5.9 视口”，通过 `:30010/remote/object/call` 实时移动 UE 5.9 3D 视口内角色、并在场景中央生成黄金遗物台座（`RELIC_FORGED_*`）
- **Ryzen 7 6800H 零显存双轨语音框架 & 一键启动脚本已落地**：
  - `apps/forge_backend/voice_asr_vad/dual_track_cpu_voice.py`（`0 MiB VRAM`、4 线程硬上限、Quiet-to-Shout 单字 RMS 门控、0.35s 慢轨冷却、`System32\onnxruntime.dll` 防劫持）
  - `scripts/download_cpu_voice_models.ps1`（国内镜像一键拉模型至 `D:\DevCaches\ONNX_Models\sherpa_voice`）
  - `scripts/launch_aegisforge_live.ps1`（一键同时启动 FastAPI `:8080`、打开 `/play` 控制台与启动 UE 5.9 编辑器！）
- **硬件健康复测**：`RAM Free 6.2 GB` | `VRAM Free 5,878 / 6,144 MiB` | `D:\ Free 104.24 GB` | `C:\ Free 8.6 GB`

---

## 二、Week 5 最终封神收口待办
1. **50+ 用例工业级双轨 Eval Harness**（覆盖越狱、LPCI 记忆投毒、并发冲突、故障降级、Action-Grounded 言行一致 + 跨家族裁判校准 `Cohen's κ > 0.6`）。
2. **静态 vs 动态约束解码 P95 TTFT 压测 + 百万 DAU 80/20 成本账本**。
3. **1 次真实 `Qwen3-4B` QLoRA SFT + DPO 微调对照表**（租几小时 AutoDL 单卡并导回本机 RTX 3060 6GB 离线运行）。
4. **3 分钟四幕黄金实机 Demo 录屏 + 两版高薪定制简历**（引擎工具链版 & 智能 NPC 平台版）。
