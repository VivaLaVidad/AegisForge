"""Phase 12.1 — Editor Pre-PIE 3D Stage & Skeletal Rig Pool + PIE Runtime Animation & Niagara WuXing Skill FX Driver.

Architecture (verified for UE 5.9 PythonScriptPlugin):
  1. `ensure_editor_world_upgraded()` runs automatically in the Editor World before PIE begins
     (invoked from `init_unreal.py` and `wire_world_gamemode()`, NEVER saves `.umap` on disk!).
     Using `EditorActorSubsystem.spawn_actor_from_class`, it spawns:
       - Dark mossy bluestone courtyard + cinematic low-angle camera + hides all legacy clutter
         (by both label and StaticMesh asset name such as SM_ManaCrystal / SM_BrassBrazier).
       - 3D 《深山妖境》 multi-layer environment (StoneSteps, RuinedMountainGate, GnarledPineTrees,
         flanking MossyStoneLanterns + warm PointLights, layered Distant Mountain Ridges).
       - Pre-allocated 3D SkeletalMeshActor character pool (`P121_SK_Hero`, `P121_SK_TreeDemon`,
         `P121_SK_Boss` + hidden `P121_SK_Boss_P2Banners`, `P121_SK_Cultist_0/1`) with multi-material
         Eastern dark-fantasy 3D meshes attached to live `SK_Mannequin` bones.
       - Pre-allocated 5-element 3D skill geometry pool (`P121_VFX_METAL/WOOD/WATER/FIRE/EARTH`).
  2. UE 5.9 duplicates all Editor World actors 1:1 into the PIE World when the player presses Play.
  3. `Phase121StageAndRigManager` binds to the PIE copies by actor label, drives 7 real AnimSequences
     (`MM_Idle`, `MM_Attack_01/02`, `MM_ChargedAttack`, `MM_Attack_03`, `MF_Rifle_Idle_ADS`,
     `MM_HitReact_Front_Lgt_01/Hvy_01`, `MM_Death_Front_01`), unfolds Boss Phase 2 3D Soul-Banners,
     and animates 3D WuXing skill geometry + real UE 5.9 Niagara `NS_Fire` / `DirectionalBurstLightweight`.
"""

from __future__ import annotations

import math
from typing import Any

import unreal

MAT_PKG = "/Game/RiftTable/Materials"
MESH_PKG = "/Game/RiftTable/Meshes"
SKM_MANNY = "/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple"
SKM_QUINN = "/Game/Characters/Mannequins/Meshes/SKM_Quinn_Simple"

ANIM_PATHS: dict[str, str] = {
    "idle": "/Game/Characters/Mannequins/Anims/Unarmed/MM_Idle",
    "attack": "/Game/Characters/Mannequins/Anims/Unarmed/Attack/MM_Attack_01",
    "attack_alt": "/Game/Characters/Mannequins/Anims/Unarmed/Attack/MM_Attack_02",
    "heavy_attack": "/Game/Characters/Mannequins/Anims/Unarmed/Attack/MM_ChargedAttack",
    "cast": "/Game/Characters/Mannequins/Anims/Unarmed/Attack/MM_Attack_03",
    "guard": "/Game/Characters/Mannequins/Anims/Rifle/MF_Rifle_Idle_ADS",
    "hit_react": "/Game/Characters/Mannequins/Anims/Rifle/HitReact/MM_HitReact_Front_Lgt_01",
    "hit_heavy": "/Game/Characters/Mannequins/Anims/Rifle/HitReact/MM_HitReact_Front_Hvy_01",
    "death": "/Game/Characters/Mannequins/Anims/Death/MM_Death_Front_01",
}

LEGACY_HIDE_PREFIXES = (
    "FX_HeroShieldDome", "FX_VFXBurstPlane", "HERO_PAWN", "ENEMY_SLOT_",
    "PED_HERO", "PED_ENEMY_", "PROP_Brazier_", "FX_PROP_Brazier_",
    "ACT_RewardAltar", "ACT_ForgeAnvil", "ACT_EndTurnBell", "PROP_DeckStack",
    "CRYSTAL_", "ORB_WX_", "CARD_HAND_", "CARD_REWARD_", "GEAR_HeroSword",
)

LEGACY_HIDE_MESH_NAMES = frozenset({
    "SM_ManaCrystal", "SM_BrassBrazier", "SM_TableCandle", "SM_TableFrame",
    "SM_TurnBell", "SM_ForgeAnvil", "SM_DeckStack", "SM_SpellBook",
    "SM_AlchemyPotion", "SM_SpritePedestal", "chest_gold", "chest_gold_lid",
    "candle_triple", "barrel_large", "torch_mounted",
    "pillar_decorated", "wall_arched", "banner_patternA_red",
})


def _hide_legacy_actors(actors_iter: Any) -> None:
    for act in actors_iter:
        if act is None:
            continue
        try:
            lbl = act.get_actor_label() if hasattr(act, "get_actor_label") else ""
            if lbl.startswith("P121_"):
                continue
            should_hide = any(lbl == p or lbl.startswith(p) for p in LEGACY_HIDE_PREFIXES)
            if not should_hide and hasattr(act, "static_mesh_component") and act.static_mesh_component:
                sm = act.static_mesh_component.static_mesh
                if sm is not None and sm.get_name() in LEGACY_HIDE_MESH_NAMES:
                    should_hide = True
            if should_hide:
                act.set_actor_hidden_in_game(True)
                act.set_actor_location(unreal.Vector(0.0, 0.0, -950.0), False, False)
        except Exception:
            pass


def _ed_spawn_sm(actor_sub, mesh_path: str, label: str, loc, rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0), hidden: bool = False):
    mesh = unreal.load_asset(mesh_path)
    if mesh is None:
        return None
    act = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector(float(loc[0]), float(loc[1]), float(loc[2])),
        unreal.Rotator(roll=float(rot[2]), pitch=float(rot[0]), yaw=float(rot[1])),
    )
    if act is None:
        return None
    act.set_actor_label(label)
    act.set_actor_scale3d(unreal.Vector(float(scale[0]), float(scale[1]), float(scale[2])))
    smc = act.static_mesh_component
    smc.set_mobility(unreal.ComponentMobility.MOVABLE)
    smc.set_static_mesh(mesh)
    smc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    if hidden:
        act.set_actor_hidden_in_game(True)
    return act


def _ed_attach_gear(actor_sub, parent_sk, mesh_path: str, label: str, socket_name: str, rel_loc=(0, 0, 0), rel_rot=(0, 0, 0), rel_scale=(1, 1, 1), align_upright: bool = True, hidden: bool = False):
    gear = _ed_spawn_sm(actor_sub, mesh_path, label, (0.0, 0.0, 0.0), hidden=hidden)
    if gear is None or parent_sk is None:
        return None
    skc = parent_sk.skeletal_mesh_component
    gear.attach_to_component(
        skc,
        unreal.Name(socket_name),
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.SNAP_TO_TARGET,
        unreal.AttachmentRule.KEEP_RELATIVE,
        False,
    )
    if align_upright:
        bone_xf = skc.get_socket_transform(unreal.Name(socket_name), unreal.RelativeTransformSpace.RTS_COMPONENT)
        bone_inv = bone_xf.rotation.inversed()
        desired_q = unreal.Rotator(pitch=float(rel_rot[0]), yaw=90.0 + float(rel_rot[1]), roll=float(rel_rot[2])).quaternion()
        local_q = bone_inv * desired_q
        local_off = bone_inv.rotate_vector(unreal.Vector(float(rel_loc[0]), float(rel_loc[1]), float(rel_loc[2])))
        gear.set_actor_relative_location(local_off, False, False)
        gear.set_actor_relative_rotation(local_q.rotator(), False, False)
    else:
        gear.set_actor_relative_location(unreal.Vector(*[float(v) for v in rel_loc]), False, False)
        gear.set_actor_relative_rotation(unreal.Rotator(roll=float(rel_rot[2]), pitch=float(rel_rot[0]), yaw=float(rel_rot[1])), False, False)
    gear.set_actor_relative_scale3d(unreal.Vector(*[float(v) for v in rel_scale]))
    return gear


def _ed_spawn_sk(actor_sub, skm_path: str, label: str, loc, yaw: float, scale: float, mat0_path: str, mat1_path: str | None = None, hidden: bool = False):
    act = actor_sub.spawn_actor_from_class(
        unreal.SkeletalMeshActor,
        unreal.Vector(float(loc[0]), float(loc[1]), float(loc[2])),
        unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(yaw)),
    )
    if act is None:
        return None
    act.set_actor_label(label)
    act.set_actor_scale3d(unreal.Vector(float(scale), float(scale), float(scale)))
    skc = act.skeletal_mesh_component
    skc.set_mobility(unreal.ComponentMobility.MOVABLE)
    skm = unreal.load_asset(skm_path)
    if skm is not None:
        skc.set_skeletal_mesh_asset(skm)
    m0 = unreal.load_asset(mat0_path)
    if m0 is not None and skc.get_num_materials() > 0:
        skc.set_material(0, m0)
    m1 = unreal.load_asset(mat1_path) if mat1_path else m0
    if m1 is not None and skc.get_num_materials() > 1:
        skc.set_material(1, m1)
    idle = unreal.load_asset(ANIM_PATHS["idle"])
    if idle is not None:
        skc.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
        skc.override_animation_data(idle, True, True, 0.0, 1.0)
    if hidden:
        act.set_actor_hidden_in_game(True)
    return act


def ensure_editor_world_upgraded() -> bool:
    """Idempotently populate the loaded Editor World (in-memory only, NEVER saves .umap!) with Phase 12.1 3D stage & rigs."""
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if les is not None and les.is_in_play_in_editor():
            return False
        actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        if actor_sub is None:
            return False
        all_acts = list(actor_sub.get_all_level_actors())
        by_lbl = {a.get_actor_label(): a for a in all_acts if a is not None and a.get_actor_label()}
        if "P121_SK_Hero" in by_lbl:
            return False

        # 1. Hide all legacy flat standees, giant white shield planes, brass bowls & white mana crystals!
        _hide_legacy_actors(all_acts)

        # 2. Reframe camera + bluestone floor + distant panorama
        cam = by_lbl.get("CAM_Tabletop_Main")
        if cam is not None:
            cam.set_actor_location(unreal.Vector(0.0, 1020.0, 345.0), False, False)
            cam.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-15.0, yaw=-90.0), False)
            if hasattr(cam, "camera_component") and cam.camera_component:
                cam.camera_component.set_field_of_view(53.0)

        playmat = by_lbl.get("TABLE_Playmat")
        mi_bluestone = unreal.load_asset(f"{MAT_PKG}/MI_P121_MossyBluestone")
        if playmat is not None and mi_bluestone is not None:
            playmat.set_actor_scale3d(unreal.Vector(22.0, 16.0, 1.0))
            playmat.set_actor_location(unreal.Vector(0.0, -120.0, 0.0), False, False)
            if playmat.static_mesh_component and playmat.static_mesh_component.get_num_materials() > 0:
                playmat.static_mesh_component.set_material(0, mi_bluestone)

        bg_act = by_lbl.get("BG_LiaozhaiLanruoTemple") or by_lbl.get("BG_LanruoCourtyardWall")
        if bg_act is not None:
            bg_act.set_actor_location(unreal.Vector(0.0, -940.0, 320.0), False, False)
            bg_act.set_actor_scale3d(unreal.Vector(28.0, 15.5, 1.0))

        # 3. Spawn Real 3D 《深山妖境》 Multi-Layer Environment (clear of X=-350..+420 battle safe zone!)
        for lbl, mp, loc, rot, sc in [
            ("P121_ENV_StoneSteps", f"{MESH_PKG}/SM_P121_StoneSteps", (0.0, -345.0, 0.0), (0.0, 0.0, 0.0), (1.15, 1.0, 1.0)),
            ("P121_ENV_RuinedGate", f"{MESH_PKG}/SM_P121_RuinedMountainGate", (0.0, -470.0, 42.0), (0.0, 0.0, 0.0), (1.18, 1.0, 1.08)),
            ("P121_ENV_Pine_L", f"{MESH_PKG}/SM_P121_GnarledPineTree", (-540.0, -300.0, 0.0), (0.0, 18.0, 0.0), (1.22, 1.22, 1.18)),
            ("P121_ENV_Pine_R", f"{MESH_PKG}/SM_P121_GnarledPineTree", (555.0, -330.0, 0.0), (0.0, 165.0, 0.0), (1.18, 1.18, 1.15)),
            ("P121_ENV_Lantern_L", f"{MESH_PKG}/SM_P121_MossyStoneLantern", (-535.0, 115.0, 0.0), (0.0, 22.0, 0.0), (0.95, 0.95, 0.95)),
            ("P121_ENV_Lantern_R", f"{MESH_PKG}/SM_P121_MossyStoneLantern", (535.0, 115.0, 0.0), (0.0, -22.0, 0.0), (0.95, 0.95, 0.95)),
            ("P121_ENV_Ridge_0", f"{MESH_PKG}/SM_P121_MountainRidge", (-120.0, -760.0, -25.0), (0.0, 0.0, 0.0), (1.45, 1.0, 1.28)),
            ("P121_ENV_Ridge_1", f"{MESH_PKG}/SM_P121_MountainRidge", (180.0, -835.0, -10.0), (0.0, 180.0, 0.0), (1.55, 1.0, 1.42)),
        ]:
            _ed_spawn_sm(actor_sub, mp, lbl, loc, rot, sc)

        for idx, lx in enumerate((-535.0, 535.0)):
            pl = actor_sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(lx, 115.0, 152.0), unreal.Rotator(0, 0, 0))
            if pl is not None:
                pl.set_actor_label(f"P121_ENV_LanternLight_{idx}")
                plc = pl.point_light_component
                plc.set_mobility(unreal.ComponentMobility.MOVABLE)
                plc.set_intensity(14.0)
                plc.set_attenuation_radius(680.0)
                plc.set_light_color(unreal.LinearColor(1.0, 0.72, 0.32, 1.0))
                plc.set_cast_shadows(False)

        # 4. Spawn Real 3D SkeletalMeshActor Pool + Live Bone-Socketed Eastern Dark-Fantasy 3D Geometry!
        # A) Hero — 道剑天师
        hero = _ed_spawn_sk(
            actor_sub, SKM_MANNY, "P121_SK_Hero", (-265.0, 25.0, 4.0), yaw=-66.0, scale=1.28,
            mat0_path=f"{MAT_PKG}/MI_P121_TaoistAzureSilk", mat1_path=f"{MAT_PKG}/MI_P121_TaoistInkNavy",
        )
        if hero is not None:
            _ed_attach_gear(actor_sub, hero, f"{MESH_PKG}/SM_P121_TaoistCrown", "P121_G_HeroCrown", "head", (0, 0, 4), (0, 0, 0), (1.0, 1.0, 1.0), True)
            _ed_attach_gear(actor_sub, hero, f"{MESH_PKG}/SM_P121_TaoistRobeMantle", "P121_G_HeroRobe", "spine_03", (0, 0, -4), (0, 0, 0), (1.02, 1.02, 1.02), True)
            _ed_attach_gear(actor_sub, hero, f"{MESH_PKG}/SM_HeroSkirt", "P121_G_HeroSkirt", "pelvis", (0, 0, -8), (0, 0, 0), (1.05, 1.05, 1.08), True)
            _ed_attach_gear(actor_sub, hero, f"{MESH_PKG}/SM_HeroSword", "P121_G_HeroSword", "hand_r", (6, 2, 0), (12, 0, -82), (1.08, 1.08, 1.08), False)
            _ed_attach_gear(actor_sub, hero, f"{MESH_PKG}/SM_P121_BaguaShield", "P121_G_HeroShield", "hand_l", (2, -8, 0), (0, 90, 0), (0.95, 0.95, 0.95), False)

        # B) Elite — 千年树妖姥姥
        tree = _ed_spawn_sk(
            actor_sub, SKM_QUINN, "P121_SK_TreeDemon", (205.0, -25.0, 4.0), yaw=66.0, scale=1.36,
            mat0_path=f"{MAT_PKG}/MI_P121_AncientTreeBark", mat1_path=f"{MAT_PKG}/MI_P121_TreeJadeSap",
        )
        if tree is not None:
            _ed_attach_gear(actor_sub, tree, f"{MESH_PKG}/SM_P121_TreeAntlerCrown", "P121_G_TreeCrown", "head", (0, 0, 2), (0, 0, 0), (1.08, 1.08, 1.08), True)
            _ed_attach_gear(actor_sub, tree, f"{MESH_PKG}/SM_P121_TreeBarkHusk", "P121_G_TreeHusk", "spine_03", (0, 0, -2), (0, 0, 0), (1.06, 1.06, 1.06), True)
            _ed_attach_gear(actor_sub, tree, f"{MESH_PKG}/SM_P121_TreeRootSkirt", "P121_G_TreeRoots", "pelvis", (0, 0, -2), (0, 0, 0), (1.08, 1.08, 1.08), True)
            _ed_attach_gear(actor_sub, tree, f"{MESH_PKG}/SM_P121_TreeVineStaff", "P121_G_TreeStaff", "hand_r", (4, 2, 0), (0, 0, -85), (1.0, 1.0, 1.0), False)

        # C) Boss — 黑山老妖 (Phase 1 + hidden Phase 2 3D Soul-Banners!)
        boss = _ed_spawn_sk(
            actor_sub, SKM_MANNY, "P121_SK_Boss", (0.0, 0.0, -900.0), yaw=66.0, scale=1.50,
            mat0_path=f"{MAT_PKG}/MI_P121_ObsidianWarlord", mat1_path=f"{MAT_PKG}/MI_P121_AntiquedBronze", hidden=True,
        )
        if boss is not None:
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_BossCrown", "P121_G_BossCrown", "head", (0, 0, 2), (0, 0, 0), (1.12, 1.12, 1.12), True, hidden=True)
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_P121_BossPauldrons", "P121_G_BossPauldrons", "spine_03", (0, 0, -2), (0, 0, 0), (1.12, 1.12, 1.12), True, hidden=True)
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_BossSkirt", "P121_G_BossSkirt", "pelvis", (0, 0, -6), (0, 0, 0), (1.15, 1.15, 1.15), True, hidden=True)
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_BossHammer", "P121_G_BossHammer", "hand_r", (6, 2, 0), (10, 0, -85), (1.18, 1.18, 1.18), False, hidden=True)
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_BossClaw", "P121_G_BossClaw", "hand_l", (4, -2, 0), (0, 0, 85), (1.08, 1.08, 1.08), False, hidden=True)
            _ed_attach_gear(actor_sub, boss, f"{MESH_PKG}/SM_P121_BossPhase2SoulBanners", "P121_SK_Boss_P2Banners", "spine_03", (0, 0, 6), (0, 0, 0), (1.15, 1.15, 1.15), True, hidden=True)

        # D) Two Ordinary Demon Cultist/Fiend Rigs (for normal encounters & Boss guards)
        for ci, (c_skm, c_mat0) in enumerate([
            (SKM_QUINN, f"{MAT_PKG}/MI_EnemyCrimson"),
            (SKM_MANNY, f"{MAT_PKG}/MI_P121_ObsidianWarlord"),
        ]):
            cult = _ed_spawn_sk(
                actor_sub, c_skm, f"P121_SK_Cultist_{ci}", (370.0, 75.0, 4.0) if ci == 0 else (0.0, 0.0, -900.0),
                yaw=66.0, scale=1.24, mat0_path=c_mat0, mat1_path=f"{MAT_PKG}/MI_GhostFlameTeal", hidden=(ci == 1),
            )
            if cult is not None:
                _ed_attach_gear(actor_sub, cult, f"{MESH_PKG}/SM_CultistHood", f"P121_G_Cult{ci}_Hood", "head", (0, 0, 2), (0, 0, 0), (1.05, 1.05, 1.05), True, hidden=(ci == 1))
                _ed_attach_gear(actor_sub, cult, f"{MESH_PKG}/SM_CultistMantle", f"P121_G_Cult{ci}_Mantle", "spine_03", (0, 0, 0), (0, 0, 0), (1.04, 1.04, 1.04), True, hidden=(ci == 1))
                _ed_attach_gear(actor_sub, cult, f"{MESH_PKG}/SM_CultistRobe", f"P121_G_Cult{ci}_Robe", "pelvis", (0, 0, -6), (0, 0, 0), (1.04, 1.04, 1.04), True, hidden=(ci == 1))
                _ed_attach_gear(actor_sub, cult, f"{MESH_PKG}/SM_CultistStaff", f"P121_G_Cult{ci}_Staff", "hand_r", (4, 2, 0), (0, 0, -85), (0.96, 0.96, 0.96), False, hidden=(ci == 1))

        # 5. Pre-allocate 5 WuXing 3D Skill Geometry Pool Actors (parked offstage until cast!)
        for el, mp in [
            ("METAL", f"{MESH_PKG}/SM_P121_VFX_MetalSwordArc"),
            ("WOOD", f"{MESH_PKG}/SM_P121_VFX_WoodVineCluster"),
            ("WATER", f"{MESH_PKG}/SM_P121_VFX_WaterFrostCrystals"),
            ("FIRE", f"{MESH_PKG}/SM_P121_VFX_FireTalismanPlume"),
            ("EARTH", f"{MESH_PKG}/SM_P121_VFX_EarthRockSpikes"),
        ]:
            _ed_spawn_sm(actor_sub, mp, f"P121_VFX_{el}", (0.0, 0.0, -950.0), (0.0, 0.0, 0.0), (1.25, 1.25, 1.25), hidden=True)

        unreal.log("[PHASE12_1] Upgraded Editor World with 3D Skeletal Characters, Deep Mountain 3D Stage & 3D WuXing VFX pool.")
        return True
    except Exception as exc:
        unreal.log_warning(f"[PHASE12_1] ensure_editor_world_upgraded skipped: {exc}")
        return False


def _set_rig_visible(act: Any, visible: bool, exclude_labels: set[str] | None = None) -> None:
    if act is None:
        return
    excl = exclude_labels or set()
    try:
        act.set_actor_hidden_in_game(not visible)
        if hasattr(act, "get_attached_actors"):
            for child in act.get_attached_actors():
                if child is None:
                    continue
                clbl = child.get_actor_label() if hasattr(child, "get_actor_label") else ""
                if clbl in excl:
                    child.set_actor_hidden_in_game(True)
                else:
                    child.set_actor_hidden_in_game(not visible)
    except Exception:
        pass


class Phase121StageAndRigManager:
    """PIE Runtime Controller binding to the Editor-duplicated 3D Skeletal Rigs, Deep Mountain Stage & 3D VFX Pool."""

    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.world = getattr(runtime, "world", None)
        self.anims: dict[str, Any] = {}
        self.lantern_lights: list[Any] = []
        self.hero_rig: dict[str, Any] | None = None
        self.enemy_rigs: dict[int, dict[str, Any]] = {}
        self.vfx_pool: dict[str, Any] = {}
        self.active_3d_fx: list[dict[str, Any]] = []
        self.skeletal_anim_log: list[dict[str, Any]] = []
        self.skill_vfx_log: list[dict[str, Any]] = []

        if self.world is not None and hasattr(unreal, "load_asset"):
            for k, path in ANIM_PATHS.items():
                try:
                    a = unreal.load_asset(path)
                    if a is not None:
                        self.anims[k] = a
                except Exception:
                    pass
            self.niagara_burst = unreal.load_asset("/Niagara/DefaultAssets/Templates/Systems/DirectionalBurstLightweight")
            self.niagara_fire = unreal.load_asset("/NiagaraToolsets/Templates/NS_Fire")
            acts = getattr(self.rt, "actors", {})
            for el in ("METAL", "WOOD", "WATER", "FIRE", "EARTH"):
                va = acts.get(f"P121_VFX_{el}")
                if va is not None:
                    self.vfx_pool[el] = va
            for li in range(2):
                pl = acts.get(f"P121_ENV_LanternLight_{li}")
                if pl is not None:
                    self.lantern_lights.append(pl)
        else:
            self.niagara_burst = None
            self.niagara_fire = None

    def setup_camera_and_environment(self) -> None:
        if self.world is None:
            return
        cam = getattr(self.rt, "cam_actor", None)
        if cam is not None:
            try:
                cam_loc = unreal.Vector(0.0, 1020.0, 345.0)
                cam.set_actor_location(cam_loc, False, False)
                cam.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-15.0, yaw=-90.0), False)
                if hasattr(cam, "camera_component") and cam.camera_component:
                    cam.camera_component.set_field_of_view(53.0)
                self.rt.cam_base_loc = cam_loc
            except Exception:
                pass
        _hide_legacy_actors(getattr(self.rt, "actors", {}).values())
        try:
            for ppv in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.PostProcessVolume):
                st = ppv.get_editor_property("settings")
                for prop, val in [
                    ("override_bloom_intensity", True), ("bloom_intensity", 0.18),
                    ("override_bloom_threshold", True), ("bloom_threshold", 1.65),
                    ("override_auto_exposure_bias", True), ("auto_exposure_bias", -0.25),
                    ("override_vignette_intensity", True), ("vignette_intensity", 0.36),
                ]:
                    try:
                        st.set_editor_property(prop, val)
                    except Exception:
                        pass
                ppv.set_editor_property("settings", st)
        except Exception:
            pass

    def ensure_hero_rig(self) -> None:
        hero_pos = (-265.0, 25.0, 4.0)
        self.rt.hero_base_loc = unreal.Vector(*hero_pos)
        if self.world is None:
            return
        act = getattr(self.rt, "actors", {}).get("P121_SK_Hero")
        if act is None:
            return
        try:
            _set_rig_visible(act, True)
            act.set_actor_location(unreal.Vector(*hero_pos), False, False)
            act.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=-66.0), False)
            act.set_actor_scale3d(unreal.Vector(1.28, 1.28, 1.28))
        except Exception:
            pass
        self.hero_rig = {
            "actor": act,
            "base_pos": unreal.Vector(*hero_pos),
            "base_yaw": -66.0,
            "base_scale": 1.28,
            "state": "idle",
            "timer": 0.0,
            "dead": False,
        }
        self.play_anim("hero", "idle", loop=True)

    def rebuild_enemy_rigs(self, enemies: list[dict[str, Any]]) -> None:
        acts = getattr(self.rt, "actors", {})
        # First park & hide all pooled enemy skeletal rigs cleanly!
        for pool_lbl in ("P121_SK_TreeDemon", "P121_SK_Boss", "P121_SK_Cultist_0", "P121_SK_Cultist_1"):
            pa = acts.get(pool_lbl)
            if pa is not None:
                _set_rig_visible(pa, False)
                try:
                    pa.set_actor_location(unreal.Vector(0.0, 0.0, -900.0), False, False)
                except Exception:
                    pass
        p2_banners = acts.get("P121_SK_Boss_P2Banners")
        if p2_banners is not None:
            try:
                p2_banners.set_actor_hidden_in_game(True)
            except Exception:
                pass
        self.enemy_rigs.clear()

        slot_positions = [
            (205.0, -25.0, 4.0),
            (370.0, 75.0, 4.0),
            (285.0, -110.0, 4.0),
        ]
        cultist_cursor = 0
        for idx, enm in enumerate(enemies):
            slot = int(enm["slot"])
            pos = slot_positions[idx % len(slot_positions)]
            enm["base_pos"] = unreal.Vector(*pos)
            enm["is_hd25d"] = False
            if self.world is None:
                continue
            nm = str(enm.get("name", ""))
            is_boss = ("BOSS" in nm) or ("黑山" in nm)
            is_tree = "树妖" in nm
            if is_boss:
                act = acts.get("P121_SK_Boss")
                sc = 1.50
                # Reset Boss back to Phase 1 Obsidian Warlord material & keep Phase 2 banners hidden!
                if act is not None:
                    try:
                        m0 = unreal.load_asset(f"{MAT_PKG}/MI_P121_ObsidianWarlord")
                        m1 = unreal.load_asset(f"{MAT_PKG}/MI_P121_AntiquedBronze")
                        skc = act.skeletal_mesh_component
                        if m0 and skc.get_num_materials() > 0:
                            skc.set_material(0, m0)
                        if m1 and skc.get_num_materials() > 1:
                            skc.set_material(1, m1)
                    except Exception:
                        pass
            elif is_tree:
                act = acts.get("P121_SK_TreeDemon")
                sc = 1.36
            else:
                act = acts.get(f"P121_SK_Cultist_{cultist_cursor % 2}")
                cultist_cursor += 1
                sc = 1.24

            if act is not None:
                _set_rig_visible(act, True, exclude_labels={"P121_SK_Boss_P2Banners"})
                try:
                    act.set_actor_location(unreal.Vector(*pos), False, False)
                    act.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=66.0), False)
                    act.set_actor_scale3d(unreal.Vector(sc, sc, sc))
                except Exception:
                    pass
                self.enemy_rigs[slot] = {
                    "actor": act,
                    "base_pos": unreal.Vector(*pos),
                    "base_yaw": 66.0,
                    "base_scale": sc,
                    "is_boss": is_boss,
                    "state": "idle",
                    "timer": 0.0,
                    "dead": False,
                }
                self.play_anim(slot, "idle", loop=True)

    def trigger_boss_phase2_3d_transform(self, boss_slot: int) -> None:
        rig = self.enemy_rigs.get(boss_slot)
        self.play_anim(boss_slot, "heavy_attack", loop=False, duration=1.15)
        if rig is None or rig.get("actor") is None:
            return
        act = rig["actor"]
        try:
            rig["base_scale"] = 1.64
            act.set_actor_scale3d(unreal.Vector(1.64, 1.64, 1.64))
            molten = unreal.load_asset(f"{MAT_PKG}/MI_P121_BloodMoonMolten")
            skc = act.skeletal_mesh_component
            if molten is not None and skc is not None:
                for i in range(skc.get_num_materials()):
                    skc.set_material(i, molten)
            p2b = getattr(self.rt, "actors", {}).get("P121_SK_Boss_P2Banners")
            if p2b is not None:
                p2b.set_actor_hidden_in_game(False)
            if self.niagara_fire is not None and self.world is not None:
                bp = rig["base_pos"]
                unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                    self.world, self.niagara_fire, unreal.Vector(bp.x, bp.y, bp.z + 45.0),
                    unreal.Rotator(0.0, 0.0, 0.0), unreal.Vector(2.8, 2.8, 2.8), True, True,
                )
        except Exception:
            pass

    def play_anim(self, role_or_slot: str | int, state: str, loop: bool = False, duration: float = 0.72, rate: float = 1.15) -> None:
        self.skeletal_anim_log.append({
            "role": str(role_or_slot),
            "state": state,
            "anim_asset": ANIM_PATHS.get(state, ANIM_PATHS["idle"]),
            "t": round(float(getattr(self.rt, "elapsed_time", 0.0)), 3),
        })
        rig = self.hero_rig if role_or_slot == "hero" else self.enemy_rigs.get(int(role_or_slot))
        if rig is None or rig.get("actor") is None:
            return
        if rig.get("dead") and state != "death":
            return
        if state == "death":
            rig["dead"] = True
            loop = False
            duration = 999.0
        rig["state"] = state
        rig["timer"] = 0.0 if loop else float(duration)
        anim = self.anims.get(state) or self.anims.get("idle")
        if anim is None:
            return
        try:
            skc = rig["actor"].skeletal_mesh_component
            skc.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
            skc.play_animation(anim, bool(loop))
            skc.set_play_rate(float(rate))
        except Exception:
            pass

    def spawn_wuxing_3d_vfx(self, elem: str, caster_loc: Any, target_loc: Any) -> None:
        el = str(elem).upper()
        if el == "FROST":
            el = "WATER"
        if el not in {"METAL", "WOOD", "WATER", "FIRE", "EARTH"}:
            el = "METAL"
        self.skill_vfx_log.append({"element": el, "t": round(float(getattr(self.rt, "elapsed_time", 0.0)), 3)})
        if self.world is None:
            return
        mode_map = {
            "METAL": ("PROJECTILE", 0.65),
            "WOOD": ("ERUPT", 0.90),
            "WATER": ("ERUPT", 0.85),
            "FIRE": ("PROJECTILE_ERUPT", 0.90),
            "EARTH": ("ERUPT", 0.90),
        }
        mode, life = mode_map[el]
        start_v = unreal.Vector(float(caster_loc.x) + 45.0, float(caster_loc.y), float(caster_loc.z) + 115.0)
        end_v = unreal.Vector(float(target_loc.x), float(target_loc.y), float(target_loc.z) + (115.0 if mode == "PROJECTILE" else 4.0))
        act = self.vfx_pool.get(el)
        if act is not None:
            try:
                act.set_actor_hidden_in_game(False)
                act.set_actor_scale3d(unreal.Vector(1.30, 1.30, 1.30))
                act.set_actor_location(start_v if "PROJECTILE" in mode else unreal.Vector(end_v.x, end_v.y, end_v.z - 60.0), False, False)
            except Exception:
                pass
            # Replace any prior active entry for the same pooled actor
            self.active_3d_fx = [f for f in self.active_3d_fx if f["elem"] != el]
            self.active_3d_fx.append({
                "actor": act, "elem": el, "mode": mode, "start": start_v, "end": end_v, "t": 0.0, "life": life,
            })
        try:
            if el == "FIRE" and self.niagara_fire is not None:
                unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                    self.world, self.niagara_fire, unreal.Vector(end_v.x, end_v.y, end_v.z + 30.0),
                    unreal.Rotator(0.0, 0.0, 0.0), unreal.Vector(2.2, 2.2, 2.2), True, True,
                )
            elif self.niagara_burst is not None:
                unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                    self.world, self.niagara_burst, unreal.Vector(end_v.x, end_v.y, end_v.z + 95.0),
                    unreal.Rotator(0.0, 0.0, 0.0), unreal.Vector(1.9, 1.9, 1.9), True, True,
                )
        except Exception:
            pass

    def tick(self, dt: float) -> None:
        t_now = float(getattr(self.rt, "elapsed_time", 0.0))
        if self.hero_rig is not None and self.hero_rig.get("actor") is not None:
            hr = self.hero_rig
            if hr["timer"] > 0.0:
                hr["timer"] -= dt
                if hr["timer"] <= 0.0:
                    nxt = "guard" if getattr(self.rt, "hero_shield", 0) > 0 else "idle"
                    self.play_anim("hero", nxt, loop=True)
            elif hr["state"] in {"idle", "guard"}:
                want = "guard" if getattr(self.rt, "hero_shield", 0) > 0 else "idle"
                if hr["state"] != want:
                    self.play_anim("hero", want, loop=True)
            bp = hr["base_pos"]
            off_x = -float(getattr(self.rt, "hero_recoil", 0.0)) * 38.0
            hd = getattr(self.rt, "hero_dash", None)
            if hd is not None:
                p = min(1.0, float(hd.get("t", 0.0)) / max(0.01, float(hd.get("duration", 0.34)) + 0.08))
                off_x += math.sin(p * math.pi) * 160.0
            try:
                hr["actor"].set_actor_location(unreal.Vector(bp.x + off_x, bp.y, bp.z), False, False)
            except Exception:
                pass

        for enm in getattr(self.rt, "enemies", []):
            slot = int(enm["slot"])
            rig = self.enemy_rigs.get(slot)
            if rig is None or rig.get("actor") is None:
                continue
            if enm.get("hp", 1) <= 0 and not rig["dead"]:
                self.play_anim(slot, "death", loop=False)
            elif rig["timer"] > 0.0 and not rig["dead"]:
                rig["timer"] -= dt
                if rig["timer"] <= 0.0:
                    self.play_anim(slot, "idle", loop=True)
            bp = rig["base_pos"]
            recoil_x = float(enm.get("recoil", 0.0)) * 42.0
            lunge_x = -math.sin(min(1.0, float(enm.get("lunge", 0.0))) * math.pi) * 145.0
            try:
                rig["actor"].set_actor_location(unreal.Vector(bp.x + recoil_x + lunge_x, bp.y, bp.z), False, False)
            except Exception:
                pass

        kept_fx = []
        for fx in self.active_3d_fx:
            fx["t"] += dt
            p = min(1.0, fx["t"] / max(0.01, fx["life"]))
            act = fx["actor"]
            if p >= 1.0:
                try:
                    act.set_actor_hidden_in_game(True)
                    act.set_actor_location(unreal.Vector(0.0, 0.0, -950.0), False, False)
                except Exception:
                    pass
                continue
            try:
                st, en = fx["start"], fx["end"]
                if fx["mode"] == "PROJECTILE":
                    k = min(1.0, p / 0.55)
                    act.set_actor_location(unreal.Vector(st.x + (en.x - st.x) * k, st.y + (en.y - st.y) * k, st.z + (en.z - st.z) * k + math.sin(k * math.pi) * 32.0), False, False)
                    act.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=p * 240.0, yaw=0.0), False)
                elif fx["mode"] == "PROJECTILE_ERUPT":
                    if p < 0.35:
                        k = p / 0.35
                        act.set_actor_location(unreal.Vector(st.x + (en.x - st.x) * k, st.y + (en.y - st.y) * k, st.z + math.sin(k * math.pi) * 65.0), False, False)
                        act.set_actor_scale3d(unreal.Vector(0.65, 0.65, 0.65))
                    else:
                        ep = (p - 0.35) / 0.65
                        sc_v = 0.9 + math.sin(ep * math.pi) * 0.85
                        act.set_actor_location(unreal.Vector(en.x, en.y, en.z), False, False)
                        act.set_actor_scale3d(unreal.Vector(sc_v, sc_v, sc_v * 1.15))
                        act.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=ep * 320.0), False)
                else:
                    rise = min(1.0, p / 0.28)
                    drop = max(0.0, 1.0 - max(0.0, (p - 0.72) / 0.28))
                    z_off = -70.0 * (1.0 - rise) - 45.0 * (1.0 - drop)
                    act.set_actor_location(unreal.Vector(en.x, en.y, en.z + z_off), False, False)
                    act.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=0.0, yaw=p * (180.0 if fx["elem"] == "WOOD" else 28.0)), False)
            except Exception:
                pass
            kept_fx.append(fx)
        self.active_3d_fx = kept_fx

        for li, pl in enumerate(self.lantern_lights):
            try:
                pl.point_light_component.set_intensity(13.5 + 2.5 * math.sin(t_now * 5.4 + li * 2.1))
            except Exception:
                pass
