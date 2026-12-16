# M2 UE5.9 项目架构独立审计 (`M2_UE5_PROJECT_ARCHITECTURE_AUDIT.md`)

- **项目路径**：`D:\Workspace\AegisForge\ue5_rift_echoes`
- **基线分支 / HEAD**：派生自 `feat/phase2-m1-game-data-foundation @ fb265790058976418c0a88293f37d0d0f88ca96f`
- **审计方式**：严格只读源码与资产核验（零写操作）
- **状态**：`PASS`

---

## 1. 工程类型与编译模型核验

经核验 `ue5_rift_echoes/RiftEchoes.uproject`、`Plugins/AegisForgeTools/AegisForgeTools.uplugin` 及 `tests/test_ue59_project_and_mcp_bridge.py`：

| 检查项 | 真实状态 | 证据位置 |
|---|---|---|
| 引擎版本 | Unreal Engine **5.9**（本机已安装 `D:\Epic Games\UE_5.9\Engine\Binaries\Win64\UnrealEditor-Cmd.exe`） | `RiftEchoes.uproject:3` |
| C++ `Source/` 目录 / `.Build.cs` / `.Target.cs` | **不存在**（故意采用 Zero-Compiler 零 MSVC 编译架构） | `ue5_rift_echoes/` 目录实扫；`test_ue59_uproject_enforces_zero_compiler_target_allow_list` |
| Blueprint / UMG / GAS / DataTable | 当前玩法未依赖 GAS 或 Blueprint 战斗图；所有核心 UClass 通过 UE 5.9 `PythonScriptPlugin` 注册 | `RiftEchoes.uproject:36-75` |
| 启动地图 | `/Game/RiftTable/Maps/L_RiftTable_Main.L_RiftTable_Main` | `Config/DefaultEngine.ini:93-94` |
| Editor 启动入口 | `Plugins/AegisForgeTools/Content/Python/init_unreal.py` 注册 `AegisForgeToolset` 并自动绑定 `RiftTableGameMode` 到 `L_RiftTable_Main` | `init_unreal.py:1-64` |
| 美术/音效资产 | `Content/RiftTable/` 已包含 24 张主卡贴图 `T_CARD_*.uasset`、材质实例 `MI_CARD_*.uasset`、中文字体 `F_RiftChinese.uasset`、6 角色水墨立绘、4 套 VFX 贴图与 10 条 WAV/BGM 资产 | `Content/RiftTable/` 实扫 |

---

## 2. 核心运行类与调用链追踪

```text
UE 5.9 Startup
  └─ PythonScriptPlugin (嵌入式 Python 3.13)
       └─ Plugins/AegisForgeTools/Content/Python/init_unreal.py
            ├─ _registration.register()  (MCP ToolsetRegistry)
            ├─ import aegis_tools.rift_table_game
            └─ ensure_rift_table_gamemode_bound() -> WorldSettings.default_game_mode = RiftTableGameMode

PIE Start (/Game/RiftTable/Maps/L_RiftTable_Main)
  └─ RiftTableGameMode (unreal.GameModeBase, rift_table_game.py:4230)
       ├─ PlayerController: RiftTableController (unreal.PlayerController, L3262)
       │    └─ 构造 RiftTableRuntime(self) (L320) -> 存入全局 _ACTIVE_SESSION
       └─ HUD: RiftTableHUD (unreal.HUD, L3284)
            └─ receive_draw_hud(size_x, size_y) (L3352) -> 绘制顶栏、手牌、悬停预览、战斗结算与交互按钮
```

---

## 3. 审计暴露的 4 个核心接入缺口

1. **硬编码开发机绝对路径**：`rift_table_game.py:51-53` 写死 `D:/Workspace/AegisForge/ue5_rift_echoes/RawAssets/card_catalog.json`、`D:/Workspace/AegisForge/data/liaozhai_bestiary.json` 与 `liaozhai_events.json`。
2. **绕过 M1 不可变发布体系**：`RiftTableRuntime.__init__` (L326) 读取 `RawAssets/card_catalog.json` 历史陈旧副本（仍含 `木生火×2`、`火生土再+10盾`、`水生木回8血` 旧文案），完全未读取 `data/releases/active_release.json`。
3. **缺少完整性与故障安全保护**：无 Pointer 解析、无 Manifest SHA-256 校验、无全文件 SHA-256 校验、无 Schema 版本检查、无非法状态枚举拦截、无 Last-Known-Good 保护。
4. **缺少运行时版本可观测性**：HUD 与 UE5 Output Log 均无法证明本局游戏实际加载的是哪个 Release ID 与 Manifest Hash。

---

## 4. 关键架构结论

1. **绝不为了“有 C++”而破坏 Zero-Compiler 架构**：引入 C++ `Source/` 将违反项目既定 Zero-Compiler 红线并直接击穿 `test_ue59_uproject_enforces_zero_compiler_target_allow_list`。
2. **必须实现零后端依赖的 UE5 原生插件适配层**：在 `AegisForgeTools/Content/Python/aegis_tools/` 新增纯 Python 标准库编写的 `runtime_release_adapter.py`（**严禁 import `apps/forge_backend`**，零 `pydantic`/`fastapi`/`sqlalchemy` 依赖），使其能原生态运行于 UE 5.9 嵌入式 Python 3.13 与自动化测试环境中。
3. **最小侵入原则**：仅对 `rift_table_game.py` 做小范围数据入口与 HUD 溯源接线，不动战斗核心公式，不重构 4,251 行游戏主体。
