# GAME_ENTITY_DATA_MODEL — 统一游戏实体数据模型与可追踪版本契约

> **设计目标**：终结当前 `card_catalog.json`（UE 端）与 `card_art_renderer.CARD_CATALOG`（仿真端）双真源漂移；建立从 **GDD 需求 → 审批单 → 版本化实体 JSON → 共享战斗核 → UE 5.9 运行时** 的 100% 端到端可追踪数据契约。

---

## 一、核心实体关系图（ER / 追溯链）

```mermaid
erDiagram
    GDDDocumentSpec ||--o{ EntityProvenance : freezes
    CopilotApprovalRecord ||--o{ ContentReleaseManifest : authorizes
    ContentReleaseManifest ||--|{ CardEntitySpec : bundles
    ContentReleaseManifest ||--|{ WaveEncounterSpec : bundles
    ContentReleaseManifest ||--|{ EventEntitySpec : bundles
    ContentReleaseManifest ||--|{ ArchetypeEntitySpec : bundles
    WaveEncounterSpec ||--|{ EnemyEntitySpec : spawns
    ArchetypeEntitySpec }o--|{ CardEntitySpec : starter_deck_refs
```

---

## 二、核心实体 Pydantic v2 Schema 草案（`extra="forbid"`）

### 2.1 可追溯元数据（所有实体强制携带）
```python
class EntityProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gdd_id: str                         # 来源 GDD ID
    gdd_version: str                    # 冻结 GDD 版本号
    approval_id: str | None = None      # 批准该版本落盘的 L4 CopilotApprovalRecord.id
    content_sha256: str                 # 由 canonical.py 计算的确定性哈希
    source_origin: Literal["BASELINE_HUMAN", "AGENT_PROPOSED_APPROVED"]
```

### 2.2 卡牌实体 `CardEntitySpec`（对齐 `card_catalog.json` + `liaozhai_combat_kernel/resolver.py`）
```python
ElementType = Literal["METAL", "WOOD", "WATER", "FIRE", "EARTH"]
TargetType = Literal["SINGLE_ENEMY", "ALL_ENEMIES", "SELF"]
SupportedStatusCmd = Literal[
    "NONE", "MARK_FIRE", "MARK_WATER", "MARK_WATER_ALL", "MARK_METAL",
    "MARK_WOOD", "MARK_EARTH", "CHAIN_6", "SHATTER_SHIELD", "DOUBLE_BURN",
    "THORNS_6", "SHIFT_WEAK", "TEMPER_NEXT"
]

class CardEntitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    card_id: str = Field(..., pattern=r"^CARD_[A-Z][A-Za-z0-9_]{2,48}$")
    name_zh: str = Field(..., min_length=2, max_length=24)
    tag_zh: str = Field(..., min_length=2, max_length=40)
    element: ElementType
    cost: int = Field(..., ge=0, le=5)
    target: TargetType
    damage: int = Field(default=0, ge=0, le=60)
    shield: int = Field(default=0, ge=0, le=50)
    draw: int = Field(default=0, ge=0, le=3)
    energy_gain: int = Field(default=0, ge=0, le=2)
    hits: int = Field(default=1, ge=1, le=5)
    apply_burn: int = Field(default=0, ge=0, le=20)
    retain: bool = False
    hp_cost: int = Field(default=0, ge=0, le=20)
    apply_status: SupportedStatusCmd = "NONE"
    temper_mult: float = Field(default=1.0, ge=1.0, le=2.0)
    desc_zh: str = Field(..., min_length=4, max_length=160)
    starter_count: int = Field(default=0, ge=0, le=4)
    art_asset_ref: str = Field(default="/Game/RiftTable/Textures/T_Card_Default")
    asset_readiness: Literal["ENGINE_READY_ASSET", "PLACEHOLDER_FALLBACK", "NEW_ASSET_REQUIRED"] = "ENGINE_READY_ASSET"
    provenance: EntityProvenance
```
- **防永动机硬规则（跨字段 Validator）**：
  - 若 `cost == 0`，禁止同时满足 `draw >= 1 and energy_gain >= 1`（杜绝零费无限抽卡回能循环）；
  - 有效单卡期望价值预算（伤害 + 护盾×0.85 + 抽牌×9 + 回能×12 + 灼烧×1.4）受按 `cost` 分档上限约束，超纲自动阻断。

### 2.3 妖魔与遭遇波次实体 `EnemyEntitySpec` & `WaveEncounterSpec`（对齐 `data/liaozhai_bestiary.json`）
```python
class SkinSkillSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(..., pattern=r"^SKIN_[A-Z0-9_]{2,32}$")
    name: str
    desc: str

class EnemyEntitySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enemy_id: str = Field(..., pattern=r"^ENM_[A-Z][A-Za-z0-9_]{2,48}$")
    slot: int = Field(..., ge=0, le=3)
    name: str
    story: str                          # 出自《聊斋志异》原著篇目
    sprite_mi: str                      # UE 材质实例路径 e.g. /Game/RiftTable/Materials/MI_CHAR_PaintedSkin
    mat: str                            # 底座材质路径
    hp: int = Field(..., ge=10, le=800)
    shield: int = Field(default=0, ge=0, le=200)
    atk: int = Field(..., ge=1, le=80)
    element: ElementType
    weakness: ElementType               # 必须符合五行相克表 WX_KE 校验！
    initial_statuses: list[str] = Field(default_factory=list)
    stagger: int = Field(..., ge=1, le=8)
    elite: bool = False
    boss: bool = False
    xp: int = Field(..., ge=10, le=300)
    ore: int = Field(..., ge=0, le=10)
    skin_skill: SkinSkillSpec
    base_pos: tuple[float, float, float]

class WaveEncounterSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wave_num: int = Field(..., ge=1, le=10)
    title: str
    lore_quote: str
    unlock_hint: str
    enemies: list[EnemyEntitySpec] = Field(..., min_length=1, max_length=3)
    provenance: EntityProvenance
```

### 2.4 发布包清单 `ContentReleaseManifest`（解决版本回滚与原子切换）
```python
class ContentReleaseManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["liaozhai-release-v1"] = "liaozhai-release-v1"
    release_id: str                     # e.g. "rel_20261215_001"
    parent_release_id: str | None = None
    gdd_id: str
    gdd_version: str
    approval_id: str                    # 强绑定已批准且已消费的 L4 审批单
    bundle_sha256: str
    cards_file: str                     # 相对路径 e.g. releases/rel_.../card_catalog.json
    bestiary_file: str                  # 相对路径 e.g. releases/rel_.../liaozhai_bestiary.json
    events_file: str                    # 相对路径 e.g. releases/rel_.../liaozhai_events.json
    crn_audit_summary: dict[str, Any]   # 审批通过前必附带的配对 CRN 仿真摘要
```
- **回滚机制**：UE 5.9 与仿真器均通过单一指针文件 `data/releases/active_release.json`（或兼容回退至当前基线路径）加载版本化内容包；回滚仅需在审批/回滚操作中将指针切回 `parent_release_id`（`O(1)` 原子替换），**绝不就地覆盖历史版本快照**。
