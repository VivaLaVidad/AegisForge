# AegisForge V3.0 · 裂隙契约（Rift Echoes / Pactbreaker）

> **架构形态**：**一核双端**（1 套生产级 Python Agent/SimCore/MCP 内核 + **UE 5.9 实机零编译 3D 铜炉箱庭与 MCP/RemoteControl 桥接端** + 5×7“战—审—锻”可玩战棋控制台）  
> **实机基线**：`Unreal Engine 5.9.0-61469031 (Python 3.13.17)` · `Ryzen 7 6800H` · `RTX 3060 Laptop 6GB` · **零 C++ 编译器开箱即跑**  
> **当前进度**：**Week 1–4 全部落地实机跑通，`160 passed in 28.17s`（0 failed）+ 29 个真实 UE 5.9 资产与 `L_CopperForge_5x7.umap` 已烘焙落盘！**

---

## 一、一键实机体验（同时拉起 UE 5.9 3D 视口 + 5×7 实时联动控制台）

```powershell
# 一键启动：FastAPI (:8080) + 浏览器 /play 战审锻控制台 + UE 5.9 RiftEchoes 3D 编辑器！
powershell -ExecutionPolicy Bypass -File "D:\Workspace\AegisForge\scripts\launch_aegisforge_live.ps1"
```

打开后推荐 **60 秒一镜到底体验顺序**：
1. 等 UE 5.9 视口加载完成（自动打开 `L_CopperForge_5x7`，点右上角透视菜单切换至 `CAM_Isometric_Diorama` 俯视微缩沙盘视角），点击网页右上角 **「刷新 UE 5.9 连接」** 看到 **`:30010 ONLINE` / `:8000 ONLINE`** 亮绿灯。
2. **① 战**：点击 **「🔥 Hook 1：灰鸦把邪教徒踹进火坑」** 或 **「⚡ 阿枢拉怪到引雷桩」**，亲眼看 **UE 5.9 3D 视口里的角色同步移动**！再打开 **「💥 注入 HTTP 503 混沌故障」** 体验 L2 熔断零呆站降级。
3. **② 审**：先点 **「⚔️ 括号越狱大法」** 看 OWASP ASI06 记忆擦除计数 +1，再点击 2 条战斗铁证亮证破防，掉出 **【空白契约胚胎】**。
4. **③ 锻**：输入一句话点击 **「锻造并跑 100 局 CRN 平衡」**，再点 **「🏗️ 同步生成至 UE 5.9 3D 视口」**——**UE 5.9 场景中央立刻拔地而起一座全新的黄金锻造遗物台座**，且支持 `Ctrl+Z` 一键原子回滚！

---

## 二、其他常用命令

```powershell
# 运行全量自动化测试 (160 passed)
cd D:\Workspace\AegisForge
python -m pytest tests/ -q

# 无头重烘焙 UE 5.9 5x7 铜炉箱庭关卡 (约 19 秒)
powershell -ExecutionPolicy Bypass -File "D:\Workspace\AegisForge\scripts\run_ue59_headless_verify.ps1"

# 国内源下载 Ryzen 7 6800H 零显存双轨 CPU 语音模型 (存至 D:\DevCaches\ONNX_Models)
powershell -ExecutionPolicy Bypass -File "D:\Workspace\AegisForge\scripts\download_cpu_voice_models.ps1"
```
