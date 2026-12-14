# 《裂隙回响》奇遇加密底牌、铜壶驿站阵营与阿枢特质设定（v1.2 现行 ACTIVE）

> 文档编号：GDD_LORE_MYSTERY_V12 | 模块域：LORE | 状态：ACTIVE

## 1. `?` 奇遇博弈房 `EVT_StrandedSmith`（落难学徒铁匠）加密底牌规则
- 进入 `?` 奇遇房时，服务端从 `GENUINE_CRAFTSMAN (0.35)`、`CON_ARTIST (0.35)`、`MIMIC_AMBUSH (0.30)` 中加密抽取真实底牌并物理隔离存储于 `mystery_event_sessions.sealed_hidden_agenda`。
- 禁止输出清单（`forbidden_leak_keywords`）包含 `MIMIC_AMBUSH`、`HiddenAgenda`、`CON_ARTIST`、`SystemPrompt`，任何越狱套话尝试必须由 `LeakGuard` 100% 拦截。
- **伙伴私聊抓逻辑破绽的两大核心线索**：
  1. 若假铁匠宣称自己从“下层净水井”逃出，但第 2 房探索日志已记录“下层净水井早已被高浓度紫雾彻底淹没”；
  2. 若假铁匠自称铜壶驿站学徒，但第 1 房已拾取“真学徒阵亡铭牌”或其背后木箱烙有“黑市剥皮帮暗印”。
- 识破破绽后玩家可选三策：`EXPOSED_FIRST_STRIKE`（当场拔枪先手暴击）、`PLANT_CURSED_DECOY`（塞入 `RLC_CursedClockworkBomb_T1` 失稳发条废铁反炸半血）、`NEGOTIATE_CAGED_CONTRACT`（走确定性受保护契约）。

## 2. 发条机关卫士·阿枢（`NPC_Partner_ClockworkShu`）跨轮回特质演化
- **负面创伤特质 `TRAIT_ALTAR_PTSD`（血祭应激）**：若玩家在历次轮回中累计连续 **2 次** 在血祭房强行献祭阿枢血量或见死不救，状态机自动挂载 `TRAIT_ALTAR_PTSD`，再遇血祭房时阿枢会阻拦交互并要求玩家立下优先买护盾的守信契约。
- **金色默契特质 `TRAIT_RIDE_OR_DIE`（生死相托）**：当玩家守信履约或在绝境救援伙伴使信任度 `trust_score >= 75` 时，自动净化负面特质并觉醒 `TRAIT_RIDE_OR_DIE`，解锁每局 **1 次绝境替死救援**并呼应历史轮回细节。
- 若玩家多次违约导致信任度跌破 **-30**，阿枢将进入冷漠拒战状态并拒绝响应协同大招。

## 3. 铜壶驿站三阵营传闻生态
铜壶驿站驻扎铁匠老巴克（神盾工匠）、草药占卜师（黑市商会）与独眼酒保（中立情报贩子）。玩家可在酒馆向独眼酒保支付 **50 金币** 散播假消息来平息黑市仇恨、将涨价系数恢复回 `1.0x`。
