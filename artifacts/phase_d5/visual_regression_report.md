# Phase D5 C.2 确定性 SSIM 视觉回归门禁与 12 类故障注入自证报告

- 基准截图: `artifacts/phase_d4/screenshots/d4_01_wave1_16x9_studio_hud.png` (`1600x903`)
- 故障检出率 (Recall): **`100.0%`** (`12/12`)
- 误报率 (FPR): **`0.0%`** (`0/4`)
- F1 分数: **`1.0000`**
- 平均单帧检测耗时: **`77.92 ms`**（SLA `< 150 ms`）

## 12 类合成故障注入检出明细

| Case ID | 故障类型 | 检出 | Global SSIM | 触发门禁规则 | 耗时 (ms) |
| :--- | :--- | :---: | :---: | :--- | :---: |
| `FI-01_purple_side_borders` | 左右紫灰空边穿帮 | PASS (检出) | 0.9615 | `REGION_SSIM_DROP:sword_hud=0.9065, REGION_SSIM_DROP:astrolabe=0.9096` | 82.82 |
| `FI-02_hand_card_overlap` | 手牌文字重叠遮挡 | PASS (检出) | 0.9655 | `REGION_SSIM_DROP:hand_band=0.8578, LOCAL_TILE_CORRUPTION:max_tile_diff=53.4` | 79.75 |
| `FI-03_bottom_hand_clipped` | 底部手牌截断丢失 | PASS (检出) | 0.9429 | `GLOBAL_SSIM_DROP:0.9429, REGION_SSIM_DROP:hand_band=0.7695` | 79.53 |
| `FI-04_dead_white_silhouette` | 角色死白过曝纸片 | PASS (检出) | 0.9576 | `REGION_SSIM_DROP:center_arena=0.8354, OVEREXPOSED_WHITE_PATCH:+0.0391` | 80.86 |
| `FI-05_missing_glyph_tofu_box` | 缺字豆腐块/黑框 | PASS (检出) | 0.9964 | `LOCAL_TILE_CORRUPTION:max_tile_diff=44.0` | 82.87 |
| `FI-06_button_icons_missing` | 战术按钮图标缺失 | PASS (检出) | 0.9854 | `REGION_SSIM_DROP:right_console=0.8215, LOCAL_TILE_CORRUPTION:max_tile_diff=81.2` | 80.42 |
| `FI-07_boss_plaque_collision` | 双Boss血条铭牌撞车 | PASS (检出) | 0.9683 | `REGION_SSIM_DROP:enemy_plaques=0.8002, LOCAL_TILE_CORRUPTION:max_tile_diff=81.1` | 81.05 |
| `FI-08_sword_hud_missing` | 剑胚四相HUD消失 | PASS (检出) | 0.9597 | `REGION_SSIM_DROP:sword_hud=0.3551, LOCAL_TILE_CORRUPTION:max_tile_diff=100.9` | 79.34 |
| `FI-09_astrolabe_neon_overexposure` | 五行罗盘荧光过曝 | PASS (检出) | 0.9774 | `REGION_SSIM_DROP:astrolabe=0.4147, LOCAL_TILE_CORRUPTION:max_tile_diff=159.0` | 77.22 |
| `FI-10_color_channel_inversion` | RGB/BGR色彩通道错位 | PASS (检出) | 0.9931 | `COLOR_CHANNEL_SHIFT:max_delta=14.7, LOCAL_TILE_CORRUPTION:max_tile_diff=90.6` | 78.17 |
| `FI-11_global_brightness_washout` | 全屏亮度过曝异常 | PASS (检出) | 0.7897 | `GLOBAL_SSIM_DROP:0.7897, REGION_SSIM_DROP:top_bar=0.7914` | 77.69 |
| `FI-12_topbar_relic_overflow` | 顶栏遗物/波次溢出撞车 | PASS (检出) | 0.9801 | `REGION_SSIM_DROP:top_bar=0.8463, LOCAL_TILE_CORRUPTION:max_tile_diff=91.3` | 75.18 |

## 4 组无故障微噪对照样本

| Case ID | 对照类型 | 误报 | Global SSIM | 耗时 (ms) |
| :--- | :--- | :---: | :---: | :---: |
| `CTRL-01_identical` | 无故障完全一致对照 | CLEAN | 1.0000 | 75.49 |
| `CTRL-02_lsb_dither_1` | 无故障±1像素微噪对照 | CLEAN | 0.9995 | 72.15 |
| `CTRL-03_gamma_1pct` | 无故障1.5%光照微漂移对照 | CLEAN | 0.9999 | 72.03 |
| `CTRL-04_dither_2` | 无故障±2像素渲染微噪对照 | CLEAN | 0.9984 | 72.22 |
