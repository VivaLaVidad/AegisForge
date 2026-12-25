# AegisForge Phase D4.5 — Win64 Packaging & Editor-Python Runtime Boundary Audit

## 1. 工程实事求是定性（绝不交付黑屏空壳包）
- **当前构建形态**：UE 5.9 **Zero-C++ 模式**（纯 Python + Blueprint + UMG/Slate + 原生资产管线）。
- **核心结论**：当前可玩垂直切片（`L_LanruoCourtyard_VS`）**不能**直接打包为无编辑器依赖的独立 Win64 Shipping `.exe` 运行——并非遗漏打包步骤，而是由 UE 5.9 官方插件目标限制决定的结构性边界：
  1. `PythonScriptPlugin` 在 UE 5.9 中模块类型为 **`UncookedOnly`**，仅在 Editor / Standalone-from-Editor 模式下可用，Cooked Shipping 游戏进程中无法执行 Python 运行时。
  2. `AegisForgeTools`（承载 `rift_table_game.py`、`phase13_liaozhai_25d_stage.py` 与 `presentation.py`）在 `ue5_rift_echoes/RiftEchoes.uproject` 中明确声明 `"TargetAllowList": ["Editor"]`。
  3. 其余开发期 Experimental/Editor 插件同样限定在 `Editor` 目标，详见下表。

---

## 2. `RiftEchoes.uproject` 插件目标与剥离清单

由 [`scripts/package_win64_demo.ps1`](../../scripts/package_win64_demo.ps1) 自动审计（绝不改写正式 `.uproject`）：

| 插件名 | `TargetAllowList` | 打包剥离策略 | 说明 |
| :--- | :---: | :---: | :--- |
| `ModelContextProtocol` | `Editor` | **打包剥离** | UE 5.9 内置编辑器 MCP，仅开发期使用 |
| `AllToolsets` / `MCPClientToolset` / `AIAssistant` | `Editor` | **打包剥离** | 编辑器 AI 工具集，禁止污染运行包 |
| `RemoteControl` / `GeometryScripting` | `Editor` | **打包剥离** | 仅编辑器远程控制与离线几何构建 |
| `AegisForgeTools` | `Editor` | **打包剥离（需迁移）** | 当前 Python 玩法核心模块 |
| `PythonScriptPlugin` / `EditorScriptingUtilities` | Editor/UncookedOnly | **不可进 Shipping** | UE 5.9 官方限制，Cooked 包不执行 Python |
| `StateTree` / `GameplayStateTree` / `SmartObjects` | Runtime | **保留** | 标准 UE Runtime AI 插件 |

---

## 3. 已验证工具链与本阶段诚实交付方案
- **环境探测**：`RunUAT.bat` 已在 `D:\Epic Games\UE_5.9\Engine\Build\BatchFiles\RunUAT.bat` 实测就绪，Win64 SDK (`10.0.26100.0`) 校验 `VALID`（见 `AutoSDKInfo.txt`）。
- **当前可用一键交付包**：[`dist/Launch_WuXing_Demo.bat`](../../dist/Launch_WuXing_Demo.bat)
  - **零硬编码绝对路径**：通过 `%~dp0..` 自动定位仓库根目录，优先读取 `%UE5_ROOT%` 并自动回退探测 `D:\Epic Games\UE_5.9` / `C:\Program Files\Epic Games\UE_5.9`。
  - **一键拉起双端**：后台启动 FastAPI `Brain Monitor`（`http://127.0.0.1:8765/monitor`），同步以 `1600×900` D3D12 窗口启动 `L_LanruoCourtyard_VS` 实机可玩切片（`AEGISFORGE_RELEASE_CHANNEL=phase15`）。
  - 实测前置条件校验：检测到已有 `UnrealEditor.exe` 运行或端口占用时友好提示，避免显存双占。

---

## 4. Phase 4 独立 Win64 Shipping `.exe` 清晰迁移路线
若项目后续进入商业独立分发阶段，需按最小成本路线完成运行态去 Python 化：
1. 将确定性战斗内核（`apps/liaozhai_combat_kernel/resolver.py`）与卡牌状态机迁移至轻量化 C++ GameInstanceSubsystem / Blueprint Function Library（保持 100% 读取相同 `data/releases/snapshots/*.json` 不可变数据包）。
2. 将 UMG 宋代水墨 HUD 绑定到 C++/Blueprint ViewModel，直接复用已导入的 `/Game/UI/StudioInk/` 26 张 4× 精雕 `Texture2D` 与 `/Game/Audio/BGM/` 3 首 `SoundWave`（资产层零返工）。
3. 使用 `scripts/package_win64_demo.ps1 -RunCookCheck` 剥离全部 Editor/MCP 插件后执行 `RunUAT BuildCookRun -platform=Win64 -clientconfig=Shipping -cook -stage -pak -archive` 输出独立 `.exe`。
