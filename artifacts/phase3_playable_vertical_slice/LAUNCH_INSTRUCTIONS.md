# 《聊斋志异·五行铸剑：兰若寺荒庭》启动与试玩说明 (`LAUNCH_INSTRUCTIONS.md`)

## 1. 环境前提

- **操作系统**：Windows 11（已实测 `10.0.22621`）
- **引擎版本**：Unreal Engine `5.9.0`（本机路径：`D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe`）
- **工程文件**：`D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject`（Zero-Compiler 架构，无需 C++ 编译即可运行）
- **活跃数据版本**：M1 Canonical Release `rel_m1_copy_aligned_v1`（`manifest_sha256: 8f58cb6b181531e1...`，位于 `D:\Workspace\AegisForge\data\releases\active_release.json`）

---

## 2. 立即启动并游玩（两种方式）

### 方式 A：命令行一键直达兰若寺垂直切片关卡（推荐）

在 PowerShell 中执行：

```powershell
& "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor.exe" `
  "D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject" `
  "/Game/RiftTable/Maps/L_LanruoCourtyard_VS" -nosplash -nop4
```

等待编辑器打开 `L_LanruoCourtyard_VS` 后，直接点击顶部工具栏绿色 **播放 (Play / Alt+P)** 按钮即可进入实机 PIE 游玩。

> `init_unreal.py` 已自动检测包含 `Lanruo` 的关卡名并绑定 `RiftTableGameMode`、`RiftTableController` 与 `RiftTableHUD`，同时通过 `RuntimeContentRegistry` 校验并加载 M1 活跃快照 `rel_m1_copy_aligned_v1`。

### 方式 B：从 Unreal Editor 手动打开

1. 双击打开 `D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject`。
2. 在底部 **内容浏览器（Content Browser）** 进入 `/Game/RiftTable/Maps/`。
3. 双击打开新生成的垂直切片关卡 **`L_LanruoCourtyard_VS`**（原正式关卡 `L_RiftTable_Main` 保持 100% 完整未改）。
4. 按 **Alt+P** 或点击顶部 **播放** 按钮开始游玩。

---

## 3. 完整游玩操作指南

| 阶段 | 操作方式 | 实际效果 |
|---|---|---|
| **开局择道** | 鼠标点击三流派之一（剑修·龙泉疾影 / 符师·八卦镇岳 / 鬼道·业火画皮），可选 0~5 劫难 | 载入对应初始牌组与遗物，进入兰若寺荒庭第 1 波遭遇战（画皮恶鬼 + 阴司纸人童） |
| **查看卡牌与 M1 溯源** | 鼠标悬停或点击底部手牌（如 `离火焚天斩`） | 弹出实时检查器显示 `M1 Release: rel_m1_copy_aligned_v1`、`Manifest: 8f58cb6b1815` 与 `木生火×1.65` 公式，并在目标头顶显示实时伤害预测（如 `预计造成 23 伤`） |
| **出牌战斗** | 鼠标点击/拖拽卡牌至敌方（或按数字键 `1`~`5`） | 调用共享战斗核 `apps/liaozhai_combat_kernel/resolver.py` 结算五行相生/相克暴击、灼烧、护盾与连击倍率 |
| **战术功能** | `V` 八卦换牌+5盾 / `X` 五行转象(1费) / `M` 古琴配乐开关 / `G` 研发管线面板 | 实时响应战斗状态与音频开关 |
| **结束回合** | 点击右下角 **结束回合** 按钮或按 **空格键（Space）** | 结算灼烧 DOT 与敌方意图反击，随后进入下一回合抽牌 |
| **胜利结算与海克斯奖励** | 击败当前波次全部妖魔 | 自动弹出三选一海克斯词条/奖励卡，随后进入 10 层路线图或可随时重新开始下一局 |

---

## 4. 一键重现 AI 关卡生成与自动化验证

### 4.1 重新生成并校验 UE 5.9 兰若寺关卡（幂等 + 自动回滚保护）

```powershell
& "D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" `
  "D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject" `
  -ExecutePythonScript="D:\Workspace\AegisForge\ue5_rift_echoes\Plugins\AegisForgeTools\Content\Python\aegis_tools\lanruo_level_builder.py" `
  -nop4 -unattended -nosplash -NullRHI
```

### 4.2 运行全量自动化回归测试（含 34 项 Phase 3 Game Eval Harness）

```powershell
Set-Location D:\Workspace\AegisForge
python -m pytest tests/ -v
```

---

## 5. 关于独立 Windows `.exe` 打包状态说明

当前版本通过 **UE 5.9 Editor GUI PIE** 完整运行与交互；独立打包 Win64 `.exe` 存在已实证的引擎架构级阻塞（`PythonScriptPlugin` 为 `UncookedOnly` 模块且 `AegisForgeTools` 仅允许 `Editor` 目标，且受保护的 Zero-Compiler 工程无 C++ `RiftEchoesEditor.target`），详见同目录 `PACKAGING_VERIFICATION.md`。
