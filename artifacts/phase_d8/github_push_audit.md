# AegisForge GitHub 开源推仓预检与零裂图审计报告

- **审计时间**: `2026-12-24T15:52:37.147416+00:00` | **待推仓/已跟踪文件总数**: `1643`（总计 `798.57 MB`）
- **总体裁决**: **`PASS · 可安全公开推送至 GitHub`**

## 一、核心红线核查表

| 核查项 | 实测结果 | 红线标准 | 状态 |
| :--- | :---: | :---: | :---: |
| `> 95 MB` GitHub 拒推大文件 | **`0`** | `0` | PASS |
| `> 50 MB` GitHub 警告大文件 | **`0`** | 提示关注 | PASS |
| `README.md` & `failure_cases/README.md` 本地链接/图片检查 | **`48`** 条（图片 `6` 张） | 全部存在 | PASS |
| 死链/缺失文件数 | **`0`** | `0` | PASS |
| 被 `.gitignore` 误屏蔽的首页图片/链接 | **`0`** | `0` | PASS |
| 根目录 `LICENSE` (MIT + 资产版权声明) | **`True`** | `True` | PASS |
| 仓库脱敏审计 (`repo_release_audit.json`) | **`True`** | `True` | PASS |

## 二、仓库体积 Top 15 文件清单

| 排名 | 体积 (MB) | 路径 |
| :---: | :---: | :--- |
| 1 | `33.143` | `assets/generated/phase_d2_audio/bgm_map_explore.wav` |
| 2 | `28.973` | `assets/generated/phase_d2_audio/bgm_combat_wuxing.wav` |
| 3 | `21.953` | `assets/generated/phase_d2_audio/bgm_boss_heishan.wav` |
| 4 | `21.285` | `ue5_rift_echoes/Content/Audio/BGM/bgm_map_explore.uasset` |
| 5 | `20.027` | `ue5_rift_echoes/Content/Characters/Mannequins/Textures/Manny/T_Manny_02_BN.uasset` |
| 6 | `19.532` | `ue5_rift_echoes/Content/Audio/BGM/bgm_combat_wuxing.uasset` |
| 7 | `16.267` | `ue5_rift_echoes/Content/Characters/Mannequins/Rigs/CR_Mannequin_Body.uasset` |
| 8 | `15.500` | `ue5_rift_echoes/Content/Characters/Mannequins/Meshes/SKM_Quinn_Simple.uasset` |
| 9 | `15.092` | `ue5_rift_echoes/Content/Characters/Mannequins/Meshes/SKM_Manny_Simple.uasset` |
| 10 | `14.196` | `ue5_rift_echoes/Content/Audio/BGM/bgm_boss_heishan.uasset` |
| 11 | `11.243` | `ue5_rift_echoes/Content/Fonts/F_KaiD2.uasset` |
| 12 | `11.157` | `ue5_rift_echoes/Content/Fonts/F_SongD2.uasset` |
| 13 | `9.303` | `ue5_rift_echoes/Content/RiftTable/Fonts/FF_RiftChinese.uasset` |
| 14 | `9.302` | `ue5_rift_echoes/RawAssets/Fonts/RiftChinese.ttf` |
| 15 | `5.383` | `ue5_rift_echoes/RawAssets/Audio/BGM_LanruoTemple.wav` |

## 三、只读人工安全推仓与封版打标命令单（绝不自动执行）

```powershell
# 1. 复核工作区状态（确认无 .env、临时日志或意外脏文件）
git status --short

# 2. 分组暂存核心工程、文档与验证产物
git add LICENSE README.md .gitignore
git add apps/forge_harness/ apps/forge_backend/ scripts/ tests/
git add docs/ failure_cases/ pipelines/ config/
git add artifacts/phase_d5/ artifacts/phase_d7/ artifacts/phase_d8/

# 3. 核对暂存清单后提交封版 commit
git diff --cached --stat
git commit -m "feat(release): seal AegisForge v1.0.0-portfolio (UE5.9 Zero-C++ + Harness + 40-task GameBench + 10/10 Security)"

# 4. 打作品集里程碑 Annotated Tag 并推送（请先核对 remote URL）
git tag -a v1.0.0-portfolio -m "AegisForge v1.0.0 Portfolio Release — UE 5.9 WuXing Sword Forge + Agent Harness"
git remote -v
git push origin HEAD
git push origin v1.0.0-portfolio
```
