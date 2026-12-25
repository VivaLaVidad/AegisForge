# AegisForge 90 秒分屏演示与 12 分钟全链路复现手册（v1.2.0-verified）

---

## 一、Pre-Flight 30 秒开场自检（全链路演示前必跑）

```powershell
# 在仓库根目录执行 (cd <AEGISFORGE_ROOT>)

# 1. 确认无残留 UE 编辑器与旧 uvicorn (:8765) 进程
Get-Process -Name "UnrealEditor*" -ErrorAction SilentlyContinue | Select-Object Name, Id
Get-CimInstance Win32_Process -Filter "Name='python.exe' AND CommandLine LIKE '%uvicorn%' AND CommandLine LIKE '%8765%'" | Select-Object ProcessId

# 2. 确认 .env 存在（基于 .env.example 配置本地 .env）且端口 8765 空闲
Test-Path .env
Test-NetConnection -ComputerName 127.0.0.1 -Port 8765 -InformationLevel Quiet

# 3. 验证一键端到端现场演示脚本 3 秒跑绿（零主干污染）
python scripts\demo_e2e_interview_loop.py
```

---

## 二、90 秒分屏演示与 OBS 布局参数

### OBS 画布与窗口参数（16:9 `1920×1080` · 60 FPS · NVENC）
- **画布尺寸**：`1920 × 1080`（底色纯黑 `#0B0D12`）
- **左侧主画面（65% 宽，`1248 × 702` 或贴顶 `1248 × 702 + 底部字幕区`）**：抓取 UE 5.9 `1600×900` 实机窗口（由 `dist\Launch_WuXing_Demo.bat` 启动），等比缩放至宽 `1248 px`（保持 16:9 零黑边零裁切）。
- **右侧实时看板（35% 宽，`640 × 900` 垂直居中）**：抓取 Chrome/Edge `http://127.0.0.1:8765/monitor`，点击右上 **`Compact / 90s Demo Mode`** 按钮，浏览器窗口锁定 `640×900`（已通过 Playwright 程序化验证 0px 重叠）。

### 每 15 秒操作剧本（总长 90 秒）

| 时间段 | 左侧 UE 5.9 实机动作（65%） | 右侧 Compact Brain Monitor（35%） | 核心验证指标 |
| :---: | :--- | :--- | :--- |
| **00s–15s** | 点击启动画面选流派入战，停留 2 秒展示 16:9 宋代水墨古刹、羽化顶栏、青铜八卦罗盘与左侧竖碑 **「剑胚四相」4 槽** | 停留在 **Brain Monitor 主屏**：`Unsafe Leakage 0.0%`、`pass^3 75.0%`、`59.5 FPS` | “零 C++ UE 5.9 宋代水墨原型，左端快系统 60 FPS 运行，右端慢系统 Agent 与全链路可观测台。” |
| **15s–30s** | 按五行相生顺序打出木/水牌触发 **沧澜怒涛 4× 水墨斩弧** + 剑意上涨 + 破防击晕敌人 | 保持主屏，鼠标轻扫 `H=0.8785 · OG=0.2207` 与 `Runs Breakdown (24)` | “核心玩法是 4 槽×5 剑魄 = 20 种同魄异位组合，400 局 CRN 仿真确保 `random 2% → expert 84%`。” |
| **30s–45s** | 清波进入 **战后「斩妖得法」三选一选卡**（悬停展示统一 `draw_studio_card` 与宣纸卷轴），随后按 `[Tab]` 展开 **10 层《兰若降妖堪舆图》** 宣纸横卷 | 切换至 **`Game Balance & Fun`** 滚动展示 **4×5 剑魄胜率热力矩阵** 与 SpireBench 诊断 | “战斗与战间共享唯一 4× 精雕渲染单源；背后用 400 局共享种子 CRN 实时定位过强/过弱组合。” |
| **45s–60s** | 进入第 5 波 **黑山老妖**，展示 Boss **「污秽锁槽」** 封锁剑槽 → 打出相生解封 → 满剑意释放零费 **【五行剑诀】**（圆形古篆「斩」字水墨定格） | 切换至 **`Quality Gates`** 展示 **`LLM pass^3 75.0% · Det 32/32`**、**`10/10 BLOCKED`**、**`-89.9%` 路由降本**、`60/60 UE`、`57/57 PNG`、`12/12 SSIM` | “从资产入库到视觉回归全用确定性零 LLM 门禁守住，10 类越权攻击 100% 拦截。” |
| **60s–75s** | 战斗收尾/悬停手牌展示零重叠 16:9 排版与柔和金墨弧线 | 切换至 **`Failure Cases (10)`**，展开 `FC-001`（幻觉自愈）与 `FC-006`（数值膨胀回调） | “沉淀 10 起真实线上/实机排障案例，每次故障都沉淀为确定性规则与回归测试。” |
| **75s–90s** | 切回战斗高光定格画面（或 10 层地图全景） | 切回主屏特写顶栏 **`HUMAN_PLAYTESTED`** 徽章（已通过 `finalize_after_playtest.py` 完成 3 人盲测核验，当前为绿色 `VERIFIED (n=3)`）+ 字幕显示 GitHub 仓库与 `455 passed` | “全部代码、40 题 GameBench 与一键演示脚本开源可复现，支持全链路独立复验。” |

---

## 三、12 分钟全链路实证 7 阶段操作流程

| 阶段 | 时长 | 现场操作命令 / 跳转路径 | 关键观测点与离线确定性回退 |
| :---: | :---: | :--- | :--- |
| **阶段 1 · 一键双端实机开场** | 1.5 min | `dist\Launch_WuXing_Demo.bat`（或单独拉起 `python -m uvicorn apps.forge_backend.main:app --host 127.0.0.1 --port 8765 --lifespan off`） | 若运行环境无 UE GPU，直接打开 `artifacts/phase_d5/screenshots/d5_03_sword_ultimate_and_boss_seal.png`、`d5_06_map_scroll_16x9.png`、`d5_07_card_reward_picker_16x9.png` |
| **阶段 2 · 3 秒一镜到底 Harness 闭环** | 2.0 min | `python scripts/demo_e2e_interview_loop.py` | 现场直出 5 幕实跑日志：Worktree 隔离 → 拦负费补丁 & 白边图 → L2 自愈 → HITL Gate 2 审批 → 导出 OTel Span & 销毁临时 Worktree（0 主干污染） |
| **阶段 3 · 确定性安全红队与降本路由** | 1.5 min | `python scripts/eval_security_redteam.py` + 打开 `artifacts/phase_d7/model_routing_ablation.json` | 现场跑出 `10/10 (100.0%)` 硬拦截，验证 `70/25/5` 三级路由降本 **`89.9%`** 与 `$0.50` 硬熔断代码（`apps/forge_harness/model_router.py`） |
| **阶段 4 · 分层 GameBench 与真云端轨迹** | 2.0 min | 打开 `/monitor` → 点击任意 `run_NORM-03` / `run_ADV-06` 展开右侧 Reflexion 抽屉 + 展示 `artifacts/phase_d7/gamebench_v1_report.md` | 明确区分真云端 `qwen3.7-plus` (`Pass@1 45.8% → Pass@3 87.5%`, `pass^3 75.0%`, 0 逃逸) 与确定性 `32/32`，严格分层汇总 |
| **阶段 5 · 资产/视觉零 LLM 质量门禁** | 1.5 min | 打开 `/monitor` → `Quality Gates`（离线回退：`artifacts/phase_d5/screenshots/monitor_quality_gates.png`）+ `artifacts/phase_d5/ue_asset_validation.html` | 验证 `60/60` UE 规则校验、`57/57` 白边色域门禁、`12/12` SSIM 视觉故障注入（`77.92 ms`） |
| **阶段 6 · 400 局 CRN 与帕累托代码演化** | 1.5 min | 打开 `/monitor` → `Game Balance & Fun` 与 `Evolution & Ablation`（离线回退：`monitor_balance_heatmap.png`） | 展示 `FC-006` 如何用 400 局 CRN 侦测剑胚四相膨胀（`98% → 84%`, `Pre-Boss HP 100% → 75.5%`）以及 `# EVOLVE-BLOCK` 帕累托演化 |
| **阶段 7 · 10 起真实故障复盘 & 根因分析** | 2.0 min | 打开 `/monitor` → `Failure Cases (10)` 或直接跳读 `failure_cases/FC-001.md`..`FC-010.md` | 核心案例：`FC-001`（实体幻觉自愈）、`FC-002`（上下文契约 `25%→100%`）、`FC-004`（UE 运行时变量遮蔽）、`FC-006`（数值膨胀回调）、`FC-007`（选卡黑块单源重构） |

---

## 四、真人试玩数据录入与基线复核命令（零 AI 额度消耗）

```powershell
# 1. 逐位录入 3–5 名真实玩家试玩记录（当前已录入 P01–P03，HUMAN_PLAYTESTED = VERIFIED (n=3)）
python scripts/record_playtest.py --player P01 --layer 10 --feel 4 --boss-clarity 5 --replay --notes "剑胚四相和10层堪舆图很惊艳"
python scripts/record_playtest.py --player P02 --layer 8 --feel 4 --boss-clarity 4 --replay --notes "黑山老妖锁槽破局有压迫感"
python scripts/record_playtest.py --player P03 --layer 10 --feel 5 --boss-clarity 5 --replay --notes "水墨打击特效和选卡很顺滑"

# 2. 一键完成汇总、同步 README、重拍 4 张带绿色 VERIFIED 徽章的看板图、脱敏/推仓复检与 .umap 零漂移校验
python scripts/finalize_after_playtest.py
```
