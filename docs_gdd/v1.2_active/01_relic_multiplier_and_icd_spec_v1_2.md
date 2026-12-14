# 《裂隙回响》肉鸽遗物、伤害乘区与防永动机规范（v1.2 现行 ACTIVE）

> 文档编号：GDD_RELICS_V12 | 模块域：RELICS | 状态：ACTIVE

## 1. 三大伤害乘区与幅度硬上限
游戏内所有遗物效果必须归入 `FLAT`（固定基础加伤）、`ADDITIVE`（加算增伤区）、`MULTIPLICATIVE`（独立乘法增伤区）三个乘区之一。
- 为防止肉鸽中后期伤害指数爆炸，单件 `MULTIPLICATIVE` 独立乘法乘区遗物的 `magnitude` 硬上限为 **0.45**（超过 0.45 将被 ConfigValidator 第四层拦截）。
- 霜火陶瓮与寒冰词条的减速比例硬上限调整为 **35%**（已废弃 v1.0 的 50% 设定）。
- 玩家持【潮湿 `APPLY_WET`】与伙伴持【感电 `CHAIN_SHOCK`】联动触发 `ELECTRO_CHARGED` 感电化学反应时，现行综合伤害倍率为 **1.28 倍**。

## 2. 内置冷却（ICD）与防“左脚踩右脚”永动机规则
- 所有遗物的 `internal_cooldown_sec` 硬底线为 **0.15 秒**，严禁配置为 0.0 或 0.05 秒以防单帧无限触发崩溃。
- 当两件及以上遗物在 `(TriggerEvent -> EmittedTriggerEvents)` 依赖图中构成有向环路（例如受击触发火焰新星、新星伤害又触发受击）时，**环路上所有遗物的 `internal_cooldown_sec` 必须 >= 0.35 秒，且必须共享相同的 `mutex_tags` 互斥保护标签**。
- 在 1000 局 `Roguelike SimCore` 仿真中，若任意 1 秒窗口内单套装备触发次数超过 **15 次**，系统直接判定为 `INFINITE_LOOP` 并阻断审批。

## 3. 核心代表遗物标准参数表
| 遗物代码 | 中文名称 | 稀有度 | 触发时机 | 效果与乘区 | 现行内置冷却 | 互斥保护标签 |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `RLC_HydroCrossbow_T1` | 寒泉水弩 | COMMON | `ON_HIT` | `APPLY_WET` / `FLAT` 18.0 | 0.25s | `ELEMENT_WATER` |
| `RLC_ThunderGolemCore_T2` | 雷纹铜枢 | RARE | `ON_STATUS_COMBO` | `CHAIN_SHOCK` / `MULTIPLICATIVE` 0.35 | 0.40s | `ELEMENT_ELECTRO` |
| `RLC_FurnaceHeart_T2` | 过热铜炉心 | RARE | `ON_HIT` | `SELF_DAMAGE_CRIT` / `ADDITIVE` 0.40 | 0.50s | `SELF_DAMAGE_LOOP_GUARD` |
| `RLC_EmberSiphon_T2` | 余烬回生印 | RARE | `ON_KILL` | `HEAL_HP` / `FLAT` 12.0 | 0.60s | `SELF_DAMAGE_LOOP_GUARD` |
| `RLC_ThornsBronzePlate_T1` | 荆棘青铜甲 | COMMON | `ON_TAKE_DAMAGE` | `GRANT_SHIELD` / `FLAT` 22.0 | 0.80s | `DEFENSE_GUARD` |
