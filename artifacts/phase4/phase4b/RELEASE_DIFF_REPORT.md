# Phase 4B Release 变更差异报告 (`RELEASE_DIFF_REPORT.md`)

- **基线父版本（历史不可变，完全保留）**：`rel_m1_copy_aligned_v1`（`manifest_sha256: 8f58cb6b181531e1edb2856ad77c6f36ffbdd1c4860d540c9504093460a91bc9`，`bundle_sha256: 3e6fb492dfe528dfbe1ff07bfdddabc3476c7622fd779e739e5deb6683b96853`）
- **新发布版本（不可变快照）**：`rel_p4_core_rebalance_v1`（`manifest_sha256: 1c155208f0021c73afb67b69ee72f837ebd774c83e18f32997b9048df54e01a6`，`bundle_sha256: ce1cd24787d8ae7cd845cea3e0e82757a57549c2d3bac724eed568de1a1816af`）
- **通道指针**：`data/releases/channels/phase4b_active_release.json`（`previous_release_id: rel_m1_copy_aligned_v1`，支持一键回滚；原 `data/releases/active_release.json` 保持指向 M1 基线零破坏）
- **Schema 版本**：`liaozhai-game-data-v1`（完全兼容 UE 5.9 `RuntimeContentRegistry`）

## 一、卡牌逐张数值差异（24 张卡）

| 卡牌 ID | 名称 | 旧版 (费/攻/盾/段/抽/能) | 新版 (费/攻/盾/段/抽/能) | 核心变化 |
|---|---|---|---|---|
| `CARD_EmberSlash` | 离火焚天斩 | 1费 / 攻14 / 盾0 / None段 / 抽0 / 能0 | 1费 / 攻7 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_LavaBurst` | 赤霄天火阵 | 2费 / 攻14 / 盾0 / None段 / 抽0 / 能0 | 2费 / 攻9 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_BronzeArc` | 庚金裂空剑 | 1费 / 攻11 / 盾0 / None段 / 抽0 / 能0 | 1费 / 攻6 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_Superconduct` | 太白破军剑 | 2费 / 攻19 / 盾0 / None段 / 抽1 / 能0 | 2费 / 攻12 / 盾0 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_FrostJar` | 玄水寒渊诀 | 1费 / 攻8 / 盾6 / None段 / 抽0 / 能0 | 1费 / 攻4 / 盾5 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_GlacierWall` | 玄冥沧澜阵 | 1费 / 攻6 / 盾14 / None段 / 抽0 / 能0 | 2费 / 攻4 / 盾12 / None段 / 抽0 / 能0 | 升费控模 |
| `CARD_ClockShield` | 厚土金钟罩 | 1费 / 攻10 / 盾12 / None段 / 抽0 / 能0 | 1费 / 攻0 / 盾8 / None段 / 抽0 / 能0 | 纯防分离 |
| `CARD_AnvilTemper` | 青木生息诀 | 1费 / 攻9 / 盾0 / None段 / 抽1 / 能0 | 1费 / 攻5 / 盾0 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_Overclock` | 万木回春阵 | 0费 / 攻0 / 盾0 / None段 / 抽2 / 能1 | 0费 / 攻0 / 盾0 / None段 / 抽1 / 能1 | 数值收敛 |
| `CARD_PactForge_Storm` | 言灵·五行天雷 | 1费 / 攻22 / 盾8 / None段 / 抽1 / 能0 | 2费 / 攻12 / 盾6 / None段 / 抽1 / 能0 | 升费控模 |
| `CARD_PactForge_Phoenix` | 言灵·朱雀涅槃 | 1费 / 攻28 / 盾0 / None段 / 抽1 / 能1 | 2费 / 攻16 / 盾0 / None段 / 抽1 / 能0 | 升费控模 |
| `CARD_PactForge_Aegis` | 言灵·八卦反震 | 1费 / 攻12 / 盾16 / None段 / 抽1 / 能0 | 2费 / 攻6 / 盾12 / None段 / 抽1 / 能0 | 升费控模 |
| `CARD_ShieldSlam` | 太极震岳掌 | 1费 / 攻6 / 盾0 / None段 / 抽0 / 能0 | 1费 / 攻5 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_BaguaMirror` | 八门金锁镜 | 2费 / 攻0 / 盾18 / None段 / 抽0 / 能0 | 2费 / 攻0 / 盾13 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_JadeRetain` | 青冥守心诀 | 1费 / 攻0 / 盾11 / None段 / 抽1 / 能0 | 1费 / 攻0 / 盾7 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_HellfireBrand` | 业火焚心印 | 1费 / 攻6 / 盾0 / None段 / 抽0 / 能0 | 1费 / 攻4 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_IgniteDouble` | 火上浇油诀 | 2费 / 攻6 / 盾0 / None段 / 抽0 / 能0 | 2费 / 攻4 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_BloodPactSlash` | 血祭画皮刃 | 1费 / 攻18 / 盾0 / None段 / 抽1 / 能0 | 1费 / 攻13 / 盾0 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_SwiftBlade` | 青萍疾刺 | 0费 / 攻6 / 盾0 / None段 / 抽1 / 能0 | 0费 / 攻4 / 盾0 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_FlowingWater` | 行云流水步 | 1费 / 攻0 / 盾5 / None段 / 抽2 / 能0 | 1费 / 攻0 / 盾5 / None段 / 抽2 / 能0 | 数值收敛 |
| `CARD_SwordDance` | 万剑归元舞 | 2费 / 攻6 / 盾0 / 3段 / 抽0 / 能0 | 2费 / 攻4 / 盾0 / 3段 / 抽0 / 能0 | 数值收敛 |
| `CARD_WuXingShift` | 五行易象符 | 0费 / 攻0 / 盾4 / None段 / 抽1 / 能0 | 0费 / 攻0 / 盾3 / None段 / 抽1 / 能0 | 数值收敛 |
| `CARD_SoulHarvest` | 幽冥摄魂斩 | 1费 / 攻10 / 盾0 / None段 / 抽0 / 能0 | 1费 / 攻8 / 盾0 / None段 / 抽0 / 能0 | 数值收敛 |
| `CARD_EarthQuake` | 山岳镇邪印 | 2费 / 攻11 / 盾10 / None段 / 抽0 / 能0 | 2费 / 攻7 / 盾9 / None段 / 抽0 / 能0 | 数值收敛 |

## 二、敌人波次数值差异（5 波 10 妖魔）

| 波次 | 槽位 | 敌人名称 | 旧版 (HP/盾/攻/初始印) | 新版 (HP/盾/攻/初始印) |
|---:|---:|---|---|---|
| Wave 1 | 0 | 画皮恶鬼 | 34 / 0 / 7 / ['WOOD'] | 40 / 0 / 9 / [] |
| Wave 1 | 1 | 阴司纸人童 | 22 / 0 / 5 / None | 30 / 0 / 7 / [] |
| Wave 2 | 0 | 青面陆判官 | 56 / 10 / 11 / None | 78 / 14 / 18 / None |
| Wave 2 | 1 | 黄符尸变僵尸 | 52 / 16 / 10 / None | 70 / 14 / 16 / None |
| Wave 3 | 0 | 千年树妖姥姥 [精英] | 124 / 22 / 18 / None | 148 / 22 / 26 / None |
| Wave 3 | 1 | 赤面画皮卒 | 58 / 14 / 13 / None | 86 / 14 / 19 / None |
| Wave 4 | 0 | 幽冥树妖王 [精英] | 134 / 26 / 19 / None | 165 / 26 / 28 / None |
| Wave 4 | 1 | 寒江判官 [精英] | 122 / 24 / 19 / None | 144 / 22 / 24 / None |
| Wave 5 | 2 | 黑山老妖 [BOSS] | 265 / 40 / 24 / None | 340 / 40 / 36 / None |
| Wave 5 | 1 | 画皮鬼将 | 70 / 16 / 14 / None | 110 / 18 / 22 / None |

## 三、完整性与回滚验证
- 历史快照 `rel_m1_baseline_v0` 与 `rel_m1_copy_aligned_v1` 均原封不动。
- `ContentReleaseManager.verify_snapshot_integrity('rel_p4_core_rebalance_v1')` 已通过全部文件 SHA-256 与 Canonical Bundle SHA-256 校验。
- 回滚方式：将 `data/releases/channels/phase4b_active_release.json` 切回 `rel_m1_copy_aligned_v1` 或使用 `RuntimeContentRegistry.load_active_release()` 默认通道即可瞬时还原。
