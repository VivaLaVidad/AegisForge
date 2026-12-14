# 《裂隙回响》箱庭机关语义图谱、怪物弱点与肉鸽导演规范（v1.2 现行 ACTIVE）

> 文档编号：GDD_CHAMBERS_V12 | 模块域：CHAMBERS | 状态：ACTIVE

## 1. 18m×18m 箱庭空间语义机关标准清单（ChamberSceneGraph）
为支撑 60FPS 零延迟语音战术连携，每个封闭箱庭房间部署 4 至 8 个具唯一语义别名与坐标的黄铜古迹机关：
- `PROP_ElectroPillar_NW`（**左上青铜引雷桩**）：坐标 `(-550, -520)`，元素标签 `ELECTRO`，常见口语别名包含“左电柱、左铜桩、引雷桩、雷柱”，与寒泉水弩挂上的 `WET` 潮湿标签联动可触发全屏感电眩晕。
- `PROP_FrostJar_NE`（**右侧霜火陶瓮**）：坐标 `(520, -480)`，元素标签 `FROST`，口语别名“右冰瓮、霜火瓮、冰罐”，击碎后施加范围霜冻，配合过热火焰触发融化反应。
- `PROP_QuenchAnvil_Center`（**中央淬火铁砧台**）：坐标 `(0, 0)`，元素标签 `CLEANSE`，口语别名“铁砧、净化高台”，站位可净化负面诅咒与灼烧。
- `PROP_SpikePlate_N`（**北侧地刺翻板**）：坐标 `(0, -680)`，元素标签 `PHYSICAL`，口语别名“地刺、北门陷阱”，适合发条卫士阿枢使用聚风铜匣聚怪踩踏。

## 2. 精英词缀与偏科克制规则
- `AFX_ReflectBrassShell`（**黄铜折射甲**）：生命倍率 `1.35x`，克制标签为 `COUNTER_RANGED_GLASS`（专门反制远程玻璃大炮流派无脑秒怪）。
- `AFX_OverclockedGears`（**超频齿轮**）：移速高达 `420 cm/s`，弱点为 `ELECTRO_CHARGED`，克制标签为 `COUNTER_OVERHEAT_FORGE`。

## 3. AI 肉鸽导演（Roguelike AI Director）有界调节区间
- 每清理完一个房间，AI 肉鸽导演根据本房失血比、清房耗时比 `TtkRatio` 与遗物强度溢出计算压力指数 `RawStress`，并将下一层难度缩放系数 `DirectorScale` 严格硬钳制在 **[0.80, 1.25]** 公平安全区间内。
- 当检测到玩家 Build 过度偏科时，导演在下一层分支中同时提供一条“高收益克制精英房”与一条“低风险安全补给房”供策略抉择。
