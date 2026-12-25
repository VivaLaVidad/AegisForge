# AegisForge 实机与看板动态演示中心（`v1.2.0-verified`）

![AegisForge 核心亮点循环预览（UE 5.9 16:9 实机 PIE × Layer D+E 沙盒生效 × Brain Monitor 控制台）](aegisforge_highlights_preview.gif)

> **90 秒有声一镜到底讲解视频（B 站 / 网盘直链预留）**：`[待填入 B 站 90s 有声讲解直链]`  
> **GitHub 原生托管高清 MP4（点击文件名后点 `View raw` 即可播放/下载）**：
> - [`demo_ue5_live_gameplay.mp4`](demo_ue5_live_gameplay.mp4) — UE 5.9 《聊斋志异·五行铸剑》16:9 实机战斗与战间闭环
> - [`demo_brain_monitor_walkthrough.mp4`](demo_brain_monitor_walkthrough.mp4) — Brain Monitor 6 视图控制台（`qwen3.7-plus` Trace / 400 局 CRN / 12/12 SSIM / 10 起故障案例库）

---

## 核心实机与工程看板四联精选

| UE 5.9 水系水墨怒涛 4× 打击特效（59.57 FPS） | 黑山老妖污秽锁槽 × 【五行剑诀】终结演出 |
| :---: | :---: |
| ![水墨怒涛特效](../../phase_d5/screenshots/d5_04_water_16x9_tidal_vfx.png) | ![黑山锁槽与五行剑诀](../../phase_d5/screenshots/d5_03_sword_ultimate_and_boss_seal.png) |
| **10 层《兰若降妖堪舆图》宋代宣纸卷轴** | **UE 5.9 Layer D+E 隔离沙盒候选 Release 实机生效（护盾 `7→8`）** |
| ![10层堪舆图卷轴](../../phase_d5/screenshots/d5_06_map_scroll_16x9.png) | ![Layer D+E 沙盒候选 Release 实机](../../phase_d9_unified_loop/ue5_layer_e_sandbox_release_pie.png) |
| **Brain Monitor 实时追踪与 `pass^3` 评测台** | **400 局 CRN 平衡与 4×5 剑魄热力矩阵** |
| ![Brain Monitor 实时看板](../../phase_d5/screenshots/monitor_live_verified.png) | ![400局CRN平衡与热力图](../../phase_d5/screenshots/monitor_balance_heatmap.png) |

---

## 一键本地复现命令

```powershell
# 1. 全量离线回归（455 passed, 0 failed, 0 skipped）
python scripts/run_guarded_cmd.py --tag pytest_all -- python -m pytest tests/ -q --tb=short

# 2. 真实云端 qwen3.7-plus 单任务 REAL_CLOUD 闭环验证（需配置 .env）
python scripts/verify_real_cloud_unified_loop.py

# 3. 真实 UE 5.9 Layer D+E（1600x900 浮动 PIE）隔离沙盒候选 Release 实机验证
python scripts/verify_ue5_layer_de_pie.py

# 4. 便携一键双端启动（1600x900 实机试玩 + Brain Monitor :8765）
dist\Launch_WuXing_Demo.bat
```

> 另见完整 12 分钟技术终面操作手册：[`docs/interview_kit/DEMO_90S_AND_12MIN_RUNBOOK.md`](../../../docs/interview_kit/DEMO_90S_AND_12MIN_RUNBOOK.md)。
