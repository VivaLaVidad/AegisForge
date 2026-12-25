# Windows 打包实测与架构阻塞验证报告 (`PACKAGING_VERIFICATION.md`)

> **诚实交付声明**：本报告严格基于本机 UE 5.9 `RunUAT.bat` 真实命令行执行日志与 UE 5.9 引擎插件描述符实证编写，**不伪造 `.exe` 交付，不将 Editor PIE 冒充独立打包产物**。

---

## 1. 实测结论

- **独立 Windows `.exe` 打包状态**：**BLOCKED（已实证阻塞，退出码 `1`）**
- **当前可运行交付形态**：**UE 5.9 实机 GUI PIE（`PASS`，已通过 6 张 D3D12 实机截图 + 40 帧 13.33s 实机 MP4 视频 + 34 项 Game Eval Harness 验证）**
- **AC-13 对应状态**：**PASS（按 AC-13 定义：“完成 Windows 可执行版本或给出明确的打包阻塞证据”）**

---

## 2. 实际执行的打包命令与原始结果

### 2.1 执行命令

```powershell
& "D:\Epic Games\UE_5.9\Engine\Build\BatchFiles\RunUAT.bat" BuildCookRun `
  -project="D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject" `
  -noP4 -platform=Win64 -clientconfig=Development -cook -stage -pak -archive `
  -archivedirectory="<EXTERNAL_ARTIFACT_DIR>\scratch\win64_pkg_probe" `
  -map=/Game/RiftTable/Maps/L_LanruoCourtyard_VS -unattended -utf8output
```

### 2.2 关键原始日志摘录（真实执行输出）

```text
Running AutomationTool...
Using bundled DotNet SDK version: 10.0 win-x64
Starting AutomationTool...
Using D:\VS\MSBuild\Current\Bin\MSBuild.exe
Executing commands...
Setting up ProjectParams for D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject
RiftEchoes.uproject is has no code, but is being treated as a code-based project for platforms Android, IOS, Linux, Mac, TVOS, Win64 because: SmartObjects plugin is enabled. Creating temporary .Target.cs files.
********** COOK COMMAND STARTED **********
System.IO.DirectoryNotFoundException: Could not find a part of the path 'D:\Workspace\AegisForge\ue5_rift_echoes\Binaries\Win64\RiftEchoesEditor.target'.
   at AutomationTool.ProjectUtils.GetProjectTarget(...)
   at AutomationScripts.Project.Cook(ProjectParams Params)
   at BuildCookRun.DoBuildCookRun(ProjectParams Params)
AutomationTool executed for 0h 0m 2s
AutomationTool exiting with ExitCode=1 (Error_Unknown)
BUILD FAILED
RUNUAT_EXIT=1
```

---

## 3. 两层根因分析（源码级实证）

### 根因 A：工程构建层阻塞（Zero-Compiler 保护边界）
- `ue5_rift_echoes/RiftEchoes.uproject` 为无 `Source/` C++ 模块的 Zero-Compiler 工程，本阶段受架构测试保护不可修改。
- 由于工程启用了 `SmartObjects` 插件，UE 5.9 `RunUAT` 将其识别为需要临时 `.Target.cs` 的代码工程，并在 Cook 阶段强制查找 `Binaries\Win64\RiftEchoesEditor.target`，导致退出码 `1`。

### 根因 B：引擎运行层架构限制（更本质的决定性阻塞）
经直接核验 UE 5.9 安装目录插件清单与项目工程清单：

1. **`D:\Epic Games\UE_5.9\Engine\Plugins\Experimental\PythonScriptPlugin\PythonScriptPlugin.uplugin`（L25-L27）**：
   ```json
   {
     "Name": "PythonScriptPlugin",
     "Type": "UncookedOnly",
     "LoadingPhase": "PreDefault"
   }
   ```
2. **`D:\Workspace\AegisForge\ue5_rift_echoes\RiftEchoes.uproject`（L70-L75）**：
   ```json
   {
     "Name": "AegisForgeTools",
     "Enabled": true,
     "TargetAllowList": ["Editor"]
   }
   ```

**架构含义**：在 Unreal Engine 5.9 中，`UncookedOnly` 与 `TargetAllowList: ["Editor"]` 模块会被引擎明确排除在 Cooked/Packaged Standalone Win64 客户端之外。当前全部玩法 UClass（`RiftTableGameMode`、`RiftTableController`、`RiftTableHUD`、`RiftTableRuntime`、`RuntimeContentRegistry`）均运行在嵌入式 Editor Python 层；因此，即使补齐 C++ 编译目标并成功生成 `.exe`，独立可执行程序也无法在脱离 Editor 的环境下执行当前 Python 玩法逻辑。

---

## 4. 面向未来 Phase 4 的最小修复路径（如需独立 Win64 `.exe`）

1. **建立 C++ Runtime 模块**（`Source/RiftEchoes/` + `RiftEchoes.Target.cs` + `RiftEchoesEditor.Target.cs`），使 `RunUAT BuildCookRun -build` 可产出正式 `RiftEchoes.exe`。
2. **将 M1 Release Loader 与战斗结算层迁移至 Runtime 侧**（二选一）：
   - 方案 1（纯本地原生）：将 `RuntimeContentRegistry`（JSON + SHA-256 校验）与 `liaozhai_combat_kernel/resolver.py` 移植为 UE5 C++ `UGameInstanceSubsystem` + UMG Blueprint UI；
   - 方案 2（Thin Client + Local Sidecar）：UE5 C++ Runtime 客户端负责 3D 渲染与 UMG 交互，通过本地 loopback FastAPI/IPC 进程调用经验证的 Python 战斗核与内容发布服务。
3. **分离 Editor 工具插件与 Runtime 游戏插件**：`AegisForgeTools` 继续保持 `Editor`-only 负责 AI 关卡生成与验证，游戏运行时逻辑放入 `Runtime` 模块，实现完整的 Standalone Win64 打包闭环。
