"""Phase 13 — Traditional Liaozhai 2.5D Layered Stage, 16-Frame 「荒祠狐魅」 Rig, Multi-Stage Fox-Fire VFX & Event-Bound Audio.

Replaces Phase 12.1's rejected blocky GeometryScript/Mannequin 3D pawns with:
  - Full-bleed Song-dynasty Gongbi moonlit deep-mountain temple backdrop (`T_BG_DeepMountainMist_P11`)
  - Grounded feathered sumi-e ink contact shadows under every character
  - Restored museum-grade Gongbi Hero (`T_CHAR_Hero`) & traditional Liaozhai enemies
  - Benchmark Ordinary Demon 「荒祠狐魅」 (Ruined-Shrine Fox Spirit):
      * 16-frame 4x4 (2048x2048) Translucent Gongbi Action Atlas (`Idle x4`, `Observe/Cast x4`, `Attack/FoxFire x4`, `HitReact x2`, `Death x2`)
      * Physically layered back Spirit Tail (`P13_FOX_SpiritTail`) driven by 60Hz harmonic sway/bristle/whip/fade
      * 4-stage 「狐火妖炎」 Skill VFX (Prep Orbs -> Curved Bezier Animated Comet -> Calligraphic Ink-Enso Impact -> Mist Dissipation)
      * 8 bespoke non-harsh Eastern folklore WAV audio assets strictly triggered by structured combat events
"""

from __future__ import annotations

import math
from typing import Any

import unreal

MAT_PKG = "/Game/RiftTable/Materials"
AUD_P13_PKG = "/Game/RiftTable/Audio/Phase13"

# Actors hidden when Phase 13 Traditional 2.5D Stage is active (retires blocky P121 mannequins & table clutter!)
HIDE_PREFIXES = (
    "P121_",
    "HERO_PAWN",
    "ENEMY_SLOT_",
    "PED_HERO",
    "PED_ENEMY_",
    "TABLE_Playmat",
    "TABLE_WalnutFrame",
    "BG_LiaozhaiLanruoTemple",
    "BG_LanruoCourtyardWall",
    "ENV_TavernStoneWall",
    "FX_HeroShieldDome",
    "FX_VFXBurstPlane",
    "FX_ProjectileOrb",
    "FX_ShockwaveRing",
    "PROP_",
    "FX_PROP_",
    "ACT_",
    "CRYSTAL_",
    "ORB_WX_",
    "CARD_HAND_",
    "CARD_REWARD_",
    "GEAR_",
)

HIDE_MESH_NAMES = frozenset({
    "SM_ManaCrystal", "SM_BrassBrazier", "SM_TableCandle", "SM_TableFrame",
    "SM_TurnBell", "SM_ForgeAnvil", "SM_DeckStack", "SM_SpellBook",
    "SM_AlchemyPotion", "SM_SpritePedestal", "chest_gold", "chest_gold_lid",
    "candle_triple", "barrel_large", "torch_mounted",
    "pillar_decorated", "wall_arched", "banner_patternA_red",
})

FOX_AUDIO_MAP: dict[str, str] = {
    "AMB_SHRINE": f"{AUD_P13_PKG}/AMB_P13_RuinedFoxShrine",
    "FOX_IDLE": f"{AUD_P13_PKG}/SFX_P13_Fox_IdleRustle",
    "FOX_CHARGE": f"{AUD_P13_PKG}/SFX_P13_Fox_SkillCharge",
    "FOXFIRE_SPAWN": f"{AUD_P13_PKG}/SFX_P13_FoxFire_Spawn",
    "FOXFIRE_FLIGHT": f"{AUD_P13_PKG}/SFX_P13_FoxFire_Flight",
    "FOXFIRE_IMPACT": f"{AUD_P13_PKG}/SFX_P13_FoxFire_Impact",
    "FOX_HIT": f"{AUD_P13_PKG}/SFX_P13_Fox_HitReact",
    "FOX_DEATH": f"{AUD_P13_PKG}/SFX_P13_Fox_Death",
}

WUXING_TINTS: dict[str, tuple[float, float, float, float]] = {
    "METAL": (0.95, 0.84, 0.48, 1.0),
    "WOOD": (0.42, 0.84, 0.62, 1.0),
    "WATER": (0.48, 0.86, 0.94, 1.0),
    "FIRE": (0.94, 0.42, 0.28, 1.0),
    "EARTH": (0.86, 0.68, 0.38, 1.0),
    "FOX_FIRE": (0.48, 0.88, 0.80, 1.0),
}


def _hide_obsolete_stage_actors(actors_iter: Any) -> None:
    for act in actors_iter:
        if act is None:
            continue
        try:
            lbl = act.get_actor_label() if hasattr(act, "get_actor_label") else ""
            if lbl.startswith("P13_") or lbl == "CAM_Tabletop_Main":
                continue
            should_hide = any(lbl == p or lbl.startswith(p) for p in HIDE_PREFIXES)
            if not should_hide and hasattr(act, "static_mesh_component") and act.static_mesh_component:
                sm = act.static_mesh_component.static_mesh
                if sm is not None and sm.get_name() in HIDE_MESH_NAMES:
                    should_hide = True
            if should_hide:
                act.set_actor_hidden_in_game(True)
                act.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
        except Exception:
            pass


def _spawn_plane(
    actor_sub: Any,
    label: str,
    mat_path: str,
    loc: tuple[float, float, float],
    scale: tuple[float, float, float],
    roll_deg: float = 86.0,
    hidden: bool = False,
    sort_priority: int = 0,
) -> Any:
    plane = unreal.load_asset("/Engine/BasicShapes/Plane")
    if plane is None:
        return None
    act = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector(float(loc[0]), float(loc[1]), float(loc[2])),
        unreal.Rotator(roll=float(roll_deg), pitch=0.0, yaw=0.0),
    )
    if act is None:
        return None
    act.set_actor_label(label)
    act.set_actor_scale3d(unreal.Vector(float(scale[0]), float(scale[1]), float(scale[2])))
    smc = act.static_mesh_component
    smc.set_mobility(unreal.ComponentMobility.MOVABLE)
    smc.set_static_mesh(plane)
    smc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    try:
        smc.set_cast_shadow(False)
    except Exception:
        pass
    try:
        smc.set_translucent_sort_priority(int(sort_priority))
    except Exception:
        pass
    mat = unreal.load_asset(mat_path)
    if mat is not None and smc.get_num_materials() > 0:
        smc.set_material(0, mat)
    if hidden:
        act.set_actor_hidden_in_game(True)
    return act


def ensure_editor_world_phase13_upgraded() -> bool:
    """Idempotently populate the loaded Editor World (in-memory only, NEVER saves .umap!) with the Phase 13 2.5D Liaozhai Stage."""
    try:
        les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if les is not None and les.is_in_play_in_editor():
            return False
        actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        if actor_sub is None:
            return False
        all_acts = list(actor_sub.get_all_level_actors())
        by_lbl = {a.get_actor_label(): a for a in all_acts if a is not None and a.get_actor_label()}
        if "P13_ENEMY_0" in by_lbl:
            _hide_obsolete_stage_actors(all_acts)
            return False

        _hide_obsolete_stage_actors(all_acts)

        # Frame theatrical side-view 2.5D camera cleanly showing the full moonlit ruined temple courtyard & characters
        cam = by_lbl.get("CAM_Tabletop_Main")
        if cam is not None:
            cam.set_actor_location(unreal.Vector(0.0, 960.0, 210.0), False, False)
            cam.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-4.0, yaw=-90.0), False)
            if hasattr(cam, "camera_component") and cam.camera_component:
                cam.camera_component.set_field_of_view(56.0)

        # Layer 0: Full-Bleed Moonlit Deep Mountain Temple Courtyard Backdrop
        _spawn_plane(
            actor_sub, "P13_BG_DeepMountain", f"{MAT_PKG}/MI_P13_BG_DeepMountainMist",
            loc=(0.0, -340.0, 126.0), scale=(12.8, 7.2, 1.0), roll_deg=86.0, hidden=False, sort_priority=-10,
        )

        # Layer 1: Grounded Sumi-e Ink Contact Shadows (planted firmly on courtyard flagstones!)
        _spawn_plane(
            actor_sub, "P13_SHADOW_Hero", f"{MAT_PKG}/MI_P13_InkShadow",
            loc=(-212.0, -4.0, 22.0), scale=(1.78, 0.50, 1.0), roll_deg=86.0, hidden=False, sort_priority=1,
        )
        _spawn_plane(
            actor_sub, "P13_SHADOW_Enemy_0", f"{MAT_PKG}/MI_P13_InkShadow",
            loc=(126.0, 4.0, 20.0), scale=(1.86, 0.52, 1.0), roll_deg=86.0, hidden=False, sort_priority=1,
        )
        _spawn_plane(
            actor_sub, "P13_SHADOW_Enemy_1", f"{MAT_PKG}/MI_P13_InkShadow",
            loc=(292.0, -20.0, 32.0), scale=(1.68, 0.48, 1.0), roll_deg=86.0, hidden=False, sort_priority=1,
        )

        # Layer 2: Restored High-Craft Gongbi Hero (道剑天师 — planted solidly on flagstones!)
        _spawn_plane(
            actor_sub, "P13_HERO_25D", f"{MAT_PKG}/MI_P13_Hero_Gongbi",
            loc=(-212.0, 0.0, 128.0), scale=(2.32, 2.32, 1.0), roll_deg=86.0, hidden=False, sort_priority=6,
        )

        # Layer 3: Benchmark 「荒祠狐魅」 Multi-Part 2.5D Rig (Independent Back Spirit Tail + 16-Frame Action Atlas Body + Slot 1/2 Gongbi Enemies)
        _spawn_plane(
            actor_sub, "P13_FOX_SpiritTail", f"{MAT_PKG}/MI_P13_FoxSpirit_Tail",
            loc=(176.0, -8.0, 102.0), scale=(1.54, 1.54, 1.0), roll_deg=86.0, hidden=False, sort_priority=4,
        )
        _spawn_plane(
            actor_sub, "P13_ENEMY_0", f"{MAT_PKG}/MI_P13_FoxSpirit_Anim",
            loc=(126.0, 10.0, 126.0), scale=(2.42, 2.42, 1.0), roll_deg=86.0, hidden=False, sort_priority=7,
        )
        _spawn_plane(
            actor_sub, "P13_ENEMY_1", f"{MAT_PKG}/MI_P13_Jiangshi_Gongbi",
            loc=(292.0, -14.0, 136.0), scale=(2.18, 2.18, 1.0), roll_deg=86.0, hidden=False, sort_priority=5,
        )
        _spawn_plane(
            actor_sub, "P13_ENEMY_2", f"{MAT_PKG}/MI_P13_PaintedSkin_Gongbi",
            loc=(0.0, 0.0, -1100.0), scale=(2.28, 2.28, 1.0), roll_deg=86.0, hidden=True, sort_priority=5,
        )

        # Layer 4: Multi-Stage 「狐火妖炎」 Skill VFX Rig (3 Orbiting Prep Orbs + Curved Bezier Comet + Calligraphic Ink-Enso Impact + Hero Hit Burst)
        for oi in range(3):
            _spawn_plane(
                actor_sub, f"P13_VFX_FoxOrb_{oi}", f"{MAT_PKG}/MI_P13_FoxFire_VFX",
                loc=(0.0, 0.0, -1100.0), scale=(0.68, 0.68, 1.0), roll_deg=86.0, hidden=True, sort_priority=12,
            )
        _spawn_plane(
            actor_sub, "P13_VFX_FoxProjectile", f"{MAT_PKG}/MI_P13_FoxFire_VFX",
            loc=(0.0, 0.0, -1100.0), scale=(1.88, 1.48, 1.0), roll_deg=86.0, hidden=True, sort_priority=14,
        )
        _spawn_plane(
            actor_sub, "P13_VFX_FoxImpact", f"{MAT_PKG}/MI_P13_FoxFire_VFX",
            loc=(0.0, 0.0, -1100.0), scale=(1.60, 1.60, 1.0), roll_deg=86.0, hidden=True, sort_priority=15,
        )
        _spawn_plane(
            actor_sub, "P13_VFX_HeroSlash", f"{MAT_PKG}/MI_P13_FoxFire_VFX",
            loc=(0.0, 0.0, -1100.0), scale=(1.55, 1.55, 1.0), roll_deg=86.0, hidden=True, sort_priority=15,
        )

        # Layer 5: Subtle Shadowless Mood Light for Fox-Fire Cast Pulse (cast_shadows=False avoids UE5 red warning!)
        fl = actor_sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(90.0, 60.0, 185.0), unreal.Rotator(0, 0, 0))
        if fl is not None:
            fl.set_actor_label("P13_FX_FoxLight")
            plc = fl.point_light_component
            plc.set_mobility(unreal.ComponentMobility.MOVABLE)
            plc.set_intensity(0.0)
            plc.set_attenuation_radius(520.0)
            plc.set_light_color(unreal.LinearColor(0.46, 0.88, 0.78, 1.0))
            plc.set_cast_shadows(False)

        unreal.log("[PHASE13] Upgraded Editor World to Traditional Liaozhai 2.5D Moonlit Stage + 16-Frame 「荒祠狐魅」 Rig.")
        return True
    except Exception as exc:
        unreal.log_warning(f"[PHASE13] ensure_editor_world_phase13_upgraded skipped: {exc}")
        return False


def _enemy_gongbi_mi(name: str) -> tuple[str, bool]:
    """Map enemy display name to its traditional Gongbi Material Instance and whether it uses the 4x4 Fox Spirit atlas."""
    if "狐魅" in name:
        return (f"{MAT_PKG}/MI_P13_FoxSpirit_Anim", True)
    if "BOSS" in name or "黑山" in name:
        return (f"{MAT_PKG}/MI_P13_Boss_Gongbi", False)
    if "树妖" in name:
        return (f"{MAT_PKG}/MI_P13_TreeDemon_Gongbi", False)
    if "陆判" in name or "判官" in name:
        return (f"{MAT_PKG}/MI_P13_JudgeLu_Gongbi", False)
    if "镜妖" in name:
        return (f"{MAT_PKG}/MI_P13_MirrorDemon_Gongbi", False)
    if "画皮" in name:
        return (f"{MAT_PKG}/MI_P13_PaintedSkin_Gongbi", False)
    return (f"{MAT_PKG}/MI_P13_Jiangshi_Gongbi", False)


class Phase13Liaozhai25DStageManager:
    """PIE Runtime Controller driving the Traditional Liaozhai 2.5D Stage, 16-Frame 「荒祠狐魅」 State Machine,
    4-Stage Fox-Fire Skill VFX, Structured Combat Events, and Event-Bound Audio."""

    def __init__(self, runtime: Any) -> None:
        self.rt = runtime
        self.world = getattr(runtime, "world", None)
        self.acts: dict[str, Any] = getattr(runtime, "actors", {})
        self.has_fox_rig: bool = (self.world is not None and ("P13_ENEMY_0" in self.acts))

        self.hero_actor: Any = self.acts.get("P13_HERO_25D")
        self.hero_shadow: Any = self.acts.get("P13_SHADOW_Hero")
        self.tail_actor: Any = self.acts.get("P13_FOX_SpiritTail")
        self.fox_light: Any = self.acts.get("P13_FX_FoxLight")
        self.vfx_orbs: list[Any] = [self.acts.get(f"P13_VFX_FoxOrb_{i}") for i in range(3)]
        self.vfx_proj: Any = self.acts.get("P13_VFX_FoxProjectile")
        self.vfx_impact: Any = self.acts.get("P13_VFX_FoxImpact")
        self.vfx_hero_slash: Any = self.acts.get("P13_VFX_HeroSlash")

        self.mids: dict[str, Any] = {}
        self.audio_cache: dict[str, Any] = {}
        self.amb_comp: Any = None

        spawn = ((getattr(runtime, "level_spec", None) or {}).get("player_spawn") or {}).get("position")
        self.hero_base_pos = tuple(float(spawn[k]) for k in ("x", "y", "z")) if spawn else (-212.0, 0.0, 128.0)
        self.hero_state: dict[str, Any] = {"state": "IDLE", "timer": 0.0, "hit_flash": 0.0}
        self.enemy_slots: dict[int, dict[str, Any]] = {}
        self.active_foxfire_fx: dict[str, Any] | None = None
        self.active_hero_slash_fx: dict[str, Any] | None = None
        self.idle_rustle_cooldown: float = 4.2

        # Structured event & audio verification logs
        self._seq_counter: int = 0
        self.structured_event_log: list[dict[str, Any]] = []
        self.audio_trigger_log: list[dict[str, Any]] = []
        self.fox_state_history: list[dict[str, Any]] = []

        if self.world is not None and hasattr(unreal, "load_asset"):
            for k, path in FOX_AUDIO_MAP.items():
                try:
                    sw = unreal.load_asset(path)
                    if sw is not None:
                        self.audio_cache[k] = sw
                except Exception:
                    pass
            try:
                self.niagara_burst = unreal.load_asset("/Niagara/DefaultAssets/Templates/Systems/DirectionalBurstLightweight")
            except Exception:
                self.niagara_burst = None
        else:
            self.niagara_burst = None

    def _get_or_make_mid(self, key: str, actor: Any, mat_path: str) -> Any:
        if actor is None:
            return None
        cached = self.mids.get(key)
        if cached is not None:
            return cached
        try:
            smc = actor.static_mesh_component
            base_m = unreal.load_asset(mat_path)
            if smc is not None and base_m is not None:
                mid = smc.create_dynamic_material_instance(0, base_m)
                if mid is not None:
                    self.mids[key] = mid
                    return mid
        except Exception:
            pass
        return None

    def _set_mid_params(
        self,
        mid: Any,
        *,
        col: int | None = None,
        row: int | None = None,
        num_cols: float | None = None,
        num_rows: float | None = None,
        hit_flash: float | None = None,
        aura_intensity: float | None = None,
        aura_tint: tuple[float, float, float, float] | None = None,
        alpha_scale: float | None = None,
        glow_boost: float | None = None,
    ) -> None:
        if mid is None or not hasattr(mid, "set_scalar_parameter_value"):
            return
        try:
            if col is not None:
                mid.set_scalar_parameter_value("ColIndex", float(col))
            if row is not None:
                mid.set_scalar_parameter_value("RowIndex", float(row))
            if num_cols is not None:
                mid.set_scalar_parameter_value("NumCols", float(num_cols))
            if num_rows is not None:
                mid.set_scalar_parameter_value("NumRows", float(num_rows))
            if hit_flash is not None:
                # Phase D4: Subtle translucent hit highlight (max 0.18) keeping full Song-ink facial & silk line art crisp!
                mid.set_scalar_parameter_value("HitFlash", float(max(0.0, min(0.18, hit_flash))))
            if aura_intensity is not None:
                mid.set_scalar_parameter_value("AuraIntensity", float(max(0.0, aura_intensity)))
            if alpha_scale is not None:
                mid.set_scalar_parameter_value("AlphaScale", float(max(0.0, min(1.0, alpha_scale))))
            if glow_boost is not None:
                mid.set_scalar_parameter_value("GlowBoost", float(glow_boost))
            if aura_tint is not None and hasattr(mid, "set_vector_parameter_value"):
                mid.set_vector_parameter_value("AuraTint", unreal.LinearColor(*aura_tint))
        except Exception:
            pass

    def emit_structured_event(
        self,
        event_type: str,
        *,
        source_id: str,
        target_id: str,
        position: tuple[float, float, float],
        direction: tuple[float, float, float],
        skill_id: str,
        animation_state: str,
    ) -> dict[str, Any]:
        self._seq_counter += 1
        t_now = round(float(getattr(self.rt, "elapsed_time", 0.0)), 4)
        ev = {
            "event_id": f"p13_ev_{self._seq_counter:04d}",
            "event_type": event_type,
            "source_id": source_id,
            "target_id": target_id,
            "position": {"x": round(float(position[0]), 2), "y": round(float(position[1]), 2), "z": round(float(position[2]), 2)},
            "direction": {"x": round(float(direction[0]), 3), "y": round(float(direction[1]), 3), "z": round(float(direction[2]), 3)},
            "skill_id": skill_id,
            "animation_state": animation_state,
            "timestamp": t_now,
            "sequence_number": self._seq_counter,
        }
        self.structured_event_log.append(ev)
        if hasattr(self.rt, "_emit_combat_event"):
            try:
                self.rt._emit_combat_event(f"P13_{event_type}", **ev)
            except Exception:
                pass
        return ev

    def play_fox_audio(self, key: str, event_id: str = "", vol: float = 0.82, pitch: float = 1.0) -> bool:
        t_now = round(float(getattr(self.rt, "elapsed_time", 0.0)), 4)
        sw = self.audio_cache.get(key)
        played = False
        if self.world is not None and sw is not None:
            try:
                unreal.GameplayStatics.play_sound2d(self.world, sw, float(vol), float(pitch), 0.0)
                played = True
            except Exception as exc:
                unreal.log_warning(f"[PHASE13_AUDIO] play_sound2d failed for {key}: {exc}")
                played = False
        self.audio_trigger_log.append({
            "audio_key": key,
            "asset_path": FOX_AUDIO_MAP.get(key, ""),
            "bound_event_id": event_id,
            "played_in_ue5": played,
            "vol": vol,
            "pitch": pitch,
            "timestamp": t_now,
        })
        return played

    def sync_backdrop_full_bleed(self, viewport_w: float = 0.0, viewport_h: float = 0.0) -> None:
        """Dynamically scale and center the 2.5D Gongbi backdrop plane to 100% full-bleed cover the camera frustum.

        Never saves the .umap on disk; runs purely in-memory at PIE start and whenever viewport size changes.
        """
        cam = getattr(self.rt, "cam_actor", None)
        if cam is None:
            return
        pc = getattr(self.rt, "pc", None)
        if (viewport_w <= 0.0 or viewport_h <= 0.0) and pc is not None:
            try:
                vw, vh = pc.get_viewport_size()
                viewport_w, viewport_h = float(vw), float(vh)
            except Exception:
                pass
        if viewport_w <= 0.0 or viewport_h <= 0.0:
            viewport_w, viewport_h = 1600.0, 900.0
        vp_key = (int(round(viewport_w)), int(round(viewport_h)))
        if getattr(self, "_last_backdrop_vp", None) == vp_key:
            return
        self._last_backdrop_vp = vp_key

        try:
            cam_loc = cam.get_actor_location()
            cam_rot = cam.get_actor_rotation()
            fov_deg = 56.0
            if hasattr(cam, "camera_component") and cam.camera_component:
                try:
                    cam.camera_component.set_editor_property("constrain_aspect_ratio", False)
                except Exception:
                    pass
                try:
                    fov_deg = float(cam.camera_component.get_editor_property("field_of_view") or 56.0)
                except Exception:
                    fov_deg = 56.0

            aspect = max(1.0, float(viewport_w) / max(1.0, float(viewport_h)))
            half_hfov = math.radians(max(20.0, min(110.0, fov_deg)) * 0.5)
            pitch_rad = math.radians(float(getattr(cam_rot, "pitch", -4.0)))

            bg_targets = []
            p13_bg = self.acts.get("P13_BG_DeepMountain")
            if p13_bg is not None:
                bg_targets.append((p13_bg, -340.0))
            for legacy_name in ("BG_LiaozhaiLanruoTemple", "BG_LanruoCourtyardWall"):
                legacy_act = getattr(self.rt, "actors", {}).get(legacy_name)
                if legacy_act is not None and legacy_act is not p13_bg:
                    bg_targets.append((legacy_act, -480.0))

            for bg_act, default_y in bg_targets:
                bl = bg_act.get_actor_location()
                bg_y = float(bl.y) if abs(float(bl.y)) > 10.0 else default_y
                dist = max(400.0, abs(float(cam_loc.y) - bg_y))
                w_vis = 2.0 * dist * math.tan(half_hfov)
                h_vis = w_vis / aspect
                # Maintain natural 16:9 artwork aspect (Cover crop + 1.24x overscan margin so edges NEVER show!)
                overscan = 1.24
                cover_w = max(w_vis, h_vis * (16.0 / 9.0)) * overscan
                cover_h = cover_w * (9.0 / 16.0)
                sx = cover_w / 100.0
                sy = cover_h / 100.0
                # Center vertically along the camera forward ray intersecting plane y = bg_y
                center_z = float(cam_loc.z) + dist * math.tan(pitch_rad)
                bg_act.set_actor_location(unreal.Vector(float(cam_loc.x), bg_y, center_z), False, False)
                bg_act.set_actor_scale3d(unreal.Vector(sx, sy, 1.0))
            unreal.log(
                f"[D3_BACKDROP_FULL_BLEED] vp={vp_key[0]}x{vp_key[1]} aspect={aspect:.3f} fov={fov_deg:.1f} targets={len(bg_targets)}"
            )
        except Exception as exc:
            unreal.log_warning(f"[D3_BACKDROP_FULL_BLEED] warn: {exc}")

    def setup_camera_and_stage(self) -> None:
        if self.world is None:
            return
        _hide_obsolete_stage_actors(self.acts.values())
        cam = getattr(self.rt, "cam_actor", None)
        if cam is not None:
            try:
                cam_loc = unreal.Vector(30.0, 1250.0, 270.0)
                cam.set_actor_location(cam_loc, False, False)
                cam.set_actor_rotation(unreal.Rotator(roll=0.0, pitch=-4.0, yaw=-90.0), False)
                if hasattr(cam, "camera_component") and cam.camera_component:
                    cam.camera_component.set_field_of_view(56.0)
                    try:
                        cam.camera_component.set_editor_property("constrain_aspect_ratio", False)
                    except Exception:
                        pass
                self.rt.cam_base_loc = cam_loc
            except Exception:
                pass
        self._last_backdrop_vp = None
        self.sync_backdrop_full_bleed()
        self.rt.hero_base_loc = unreal.Vector(*self.hero_base_pos)
        if self.hero_actor is not None:
            try:
                self.hero_actor.set_actor_hidden_in_game(False)
                self.hero_actor.set_actor_location(unreal.Vector(*self.hero_base_pos), False, False)
                self.hero_actor.set_actor_rotation(unreal.Rotator(roll=86.0, pitch=0.0, yaw=0.0), False)
                self.hero_actor.set_actor_scale3d(unreal.Vector(2.32, 2.32, 1.0))
            except Exception:
                pass
            self._get_or_make_mid("hero", self.hero_actor, f"{MAT_PKG}/MI_P13_Hero_Gongbi")
        if self.hero_shadow is not None:
            try:
                self.hero_shadow.set_actor_hidden_in_game(False)
                self.hero_shadow.set_actor_location(unreal.Vector(self.hero_base_pos[0], -4.0, 22.0), False, False)
            except Exception:
                pass
        # Soft post-process tuning so Gongbi mineral pigments stay faithful & unwashed (no over-bloom!)
        try:
            for ppv in unreal.GameplayStatics.get_all_actors_of_class(self.world, unreal.PostProcessVolume):
                st = ppv.get_editor_property("settings")
                for prop, val in [
                    ("override_bloom_intensity", True), ("bloom_intensity", 0.14),
                    ("override_bloom_threshold", True), ("bloom_threshold", 1.35),
                    ("override_auto_exposure_bias", True), ("auto_exposure_bias", 0.0),
                    ("override_vignette_intensity", True), ("vignette_intensity", 0.24),
                ]:
                    try:
                        st.set_editor_property(prop, val)
                    except Exception:
                        pass
                ppv.set_editor_property("settings", st)
        except Exception:
            pass
        # Start subtle single-instance Ruined Fox Shrine ambience once
        if self.amb_comp is None and self.audio_cache.get("AMB_SHRINE") is not None:
            try:
                self.amb_comp = unreal.GameplayStatics.spawn_sound2d(
                    self.world, self.audio_cache["AMB_SHRINE"], 0.24, 1.0, 0.0, None, False, True
                )
                self.audio_trigger_log.append({
                    "audio_key": "AMB_SHRINE",
                    "asset_path": FOX_AUDIO_MAP["AMB_SHRINE"],
                    "bound_event_id": "STAGE_INIT",
                    "played_in_ue5": self.amb_comp is not None,
                    "vol": 0.24,
                    "pitch": 1.0,
                    "timestamp": round(float(getattr(self.rt, "elapsed_time", 0.0)), 4),
                })
            except Exception as exc:
                unreal.log_warning(f"[PHASE13_AUDIO] spawn_sound2d failed: {exc}")

    def rebuild_enemies(self, enemies: list[dict[str, Any]]) -> None:
        # Reset & hide all pooled slots & VFX planes cleanly
        for i in range(3):
            a = self.acts.get(f"P13_ENEMY_{i}")
            sh = self.acts.get(f"P13_SHADOW_Enemy_{i}")
            if a is not None:
                try:
                    a.set_actor_hidden_in_game(True)
                    a.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
                except Exception:
                    pass
            if sh is not None:
                try:
                    sh.set_actor_hidden_in_game(True)
                except Exception:
                    pass
        if self.tail_actor is not None:
            try:
                self.tail_actor.set_actor_hidden_in_game(True)
            except Exception:
                pass
        self._hide_foxfire_vfx()
        self.enemy_slots.clear()

        slot_layouts = [
            ((126.0, 10.0, 126.0), (126.0, 4.0, 20.0), 2.42),
            ((292.0, -14.0, 136.0), (292.0, -20.0, 32.0), 2.18),
            ((210.0, -40.0, 144.0), (210.0, -44.0, 38.0), 2.24),
        ]

        for idx, enm in enumerate(enemies):
            slot = int(enm["slot"])
            pos, sh_pos, sc = slot_layouts[idx % len(slot_layouts)]
            spawns = (getattr(self.rt, "level_spec", None) or {}).get("enemy_spawns", [])
            if slot < len(spawns):
                spawn = spawns[slot].get("position")
                if spawn:
                    pos = tuple(float(spawn[k]) for k in ("x", "y", "z"))
                    sh_pos = (pos[0], pos[1], sh_pos[2])
            nm = str(enm.get("name", ""))
            is_boss = ("BOSS" in nm) or ("黑山" in nm)
            if is_boss:
                sc = 2.85
                pos = (165.0, 6.0, 184.0)
                sh_pos = (165.0, 0.0, 56.0)
            mi_path, is_fox = _enemy_gongbi_mi(nm)
            enm["base_pos"] = unreal.Vector(*pos)
            enm["is_fox_spirit"] = is_fox

            act = self.acts.get(f"P13_ENEMY_{idx}")
            sh_act = self.acts.get(f"P13_SHADOW_Enemy_{idx}")
            mid = None
            tail_mid = None
            if act is not None:
                try:
                    act.set_actor_hidden_in_game(False)
                    act.set_actor_location(unreal.Vector(*pos), False, False)
                    act.set_actor_rotation(unreal.Rotator(roll=86.0, pitch=0.0, yaw=0.0), False)
                    act.set_actor_scale3d(unreal.Vector(sc, sc, 1.0))
                except Exception:
                    pass
                # Recreate dynamic material cleanly when switching enemy type in same slot!
                mid_key = f"enemy_{idx}"
                self.mids.pop(mid_key, None)
                mid = self._get_or_make_mid(mid_key, act, mi_path)
                self._set_mid_params(
                    mid,
                    col=0, row=0,
                    num_cols=4.0 if is_fox else 1.0,
                    num_rows=4.0 if is_fox else 1.0,
                    hit_flash=0.0, aura_intensity=0.0, alpha_scale=1.0,
                )
            if sh_act is not None:
                try:
                    sh_act.set_actor_hidden_in_game(False)
                    sh_act.set_actor_location(unreal.Vector(*sh_pos), False, False)
                except Exception:
                    pass
            if is_fox and self.tail_actor is not None:
                try:
                    self.tail_actor.set_actor_hidden_in_game(False)
                    self.tail_actor.set_actor_location(unreal.Vector(pos[0] + 52.0, pos[1] - 16.0, pos[2] - 26.0), False, False)
                except Exception:
                    pass
                tail_mid = self._get_or_make_mid("fox_tail", self.tail_actor, f"{MAT_PKG}/MI_P13_FoxSpirit_Tail")
                self._set_mid_params(tail_mid, alpha_scale=0.46, aura_intensity=0.06, aura_tint=WUXING_TINTS["FOX_FIRE"])

            self.enemy_slots[slot] = {
                "slot": slot,
                "name": nm,
                "is_fox": is_fox,
                "actor": act,
                "shadow": sh_act,
                "mid": mid,
                "tail_mid": tail_mid,
                "base_pos": pos,
                "shadow_pos": sh_pos,
                "base_scale": sc,
                "state": "IDLE",
                "state_t": 0.0,
                "state_dur": 0.0,
                "frame_col": 0,
                "frame_row": 0,
                "dead": False,
                "death_t": 0.0,
                "hit_flash": 0.0,
            }
            if is_fox:
                ev = self.emit_structured_event(
                    "ENTITY_SPAWNED",
                    source_id="ENEMY_FOX_SPIRIT",
                    target_id="STAGE_COURTYARD",
                    position=pos,
                    direction=(-1.0, 0.0, 0.0),
                    skill_id="NONE",
                    animation_state="IDLE",
                )
                self._record_fox_state("IDLE", 0, 0, ev["event_id"])

    def _record_fox_state(self, state: str, row: int, col: int, event_id: str = "") -> None:
        self.fox_state_history.append({
            "state": state,
            "row": row,
            "col": col,
            "frame_index": row * 4 + col,
            "event_id": event_id,
            "t": round(float(getattr(self.rt, "elapsed_time", 0.0)), 4),
        })

    def set_fox_observe(self, slot: int, trigger_audio: bool = True) -> None:
        info = self.enemy_slots.get(slot)
        if info is None or not info["is_fox"] or info["dead"]:
            return
        info["state"] = "OBSERVE"
        info["state_t"] = 0.0
        info["state_dur"] = 1.60
        ev = self.emit_structured_event(
            "FOX_OBSERVE_TELEGRAPH",
            source_id="ENEMY_FOX_SPIRIT",
            target_id="HERO_DAOJIAN",
            position=info["base_pos"],
            direction=(-1.0, 0.0, 0.0),
            skill_id="SKILL_FOX_FIRE",
            animation_state="OBSERVE",
        )
        self._record_fox_state("OBSERVE", 1, 0, ev["event_id"])
        if trigger_audio:
            self.play_fox_audio("FOX_CHARGE", event_id=ev["event_id"], vol=0.72)

    def trigger_fox_fire_skill(self, slot: int) -> None:
        """Trigger the complete 4-Stage 「狐火妖炎」 Skill Sequence (Prep -> Formation/Flight -> Impact -> Dissipation)."""
        info = self.enemy_slots.get(slot)
        if info is None or info["dead"]:
            return
        src = info["base_pos"]
        dst = self.hero_base_pos
        dx = dst[0] - src[0]
        dy = dst[1] - src[1]
        dz = dst[2] - src[2]
        n = max(1e-5, math.sqrt(dx * dx + dy * dy + dz * dz))
        dir_v = (dx / n, dy / n, dz / n)

        info["state"] = "ATTACK"
        info["state_t"] = 0.0
        info["state_dur"] = 1.38
        ev = self.emit_structured_event(
            "FOX_FIRE_CAST_START",
            source_id="ENEMY_FOX_SPIRIT" if info["is_fox"] else f"ENEMY_SLOT_{slot}",
            target_id="HERO_DAOJIAN",
            position=src,
            direction=dir_v,
            skill_id="SKILL_FOX_FIRE",
            animation_state="ATTACK",
        )
        if info["is_fox"]:
            self._record_fox_state("ATTACK", 2, 0, ev["event_id"])
            self.play_fox_audio("FOX_CHARGE", event_id=ev["event_id"], vol=0.78)

        # Initialize 4-stage kinematic Fox-Fire VFX controller!
        self.active_foxfire_fx = {
            "slot": slot,
            "t": 0.0,
            "src": (src[0] - 42.0, 26.0, src[2] + 8.0),
            "ctrl": ((src[0] + dst[0]) * 0.5, 28.0, max(src[2], dst[2]) + 86.0),
            "dst": (dst[0] + 18.0, 26.0, dst[2] + 6.0),
            "spawn_sfx_done": False,
            "flight_sfx_done": False,
            "impact_done": False,
            "dissipate_logged": False,
            "dir": dir_v,
        }
        # Prepare VFX dynamic materials
        for oi, orb in enumerate(self.vfx_orbs):
            if orb is not None:
                self._get_or_make_mid(f"fox_orb_{oi}", orb, f"{MAT_PKG}/MI_P13_FoxFire_VFX")
        if self.vfx_proj is not None:
            self._get_or_make_mid("fox_proj", self.vfx_proj, f"{MAT_PKG}/MI_P13_FoxFire_VFX")
        if self.vfx_impact is not None:
            self._get_or_make_mid("fox_impact", self.vfx_impact, f"{MAT_PKG}/MI_P13_FoxFire_VFX")

    def trigger_enemy_hit_or_death(self, slot: int, killed: bool, elem: str = "METAL") -> None:
        info = self.enemy_slots.get(slot)
        if info is None:
            return
        pos = info["base_pos"]
        self.spawn_hero_wuxing_burst(pos, elem)
        if killed:
            if info["dead"]:
                return
            info["dead"] = True
            info["state"] = "DEATH"
            info["state_t"] = 0.0
            info["death_t"] = 0.0
            info["hit_flash"] = 0.95
            ev = self.emit_structured_event(
                "ENTITY_DEATH",
                source_id="HERO_DAOJIAN",
                target_id="ENEMY_FOX_SPIRIT" if info["is_fox"] else f"ENEMY_SLOT_{slot}",
                position=pos,
                direction=(1.0, 0.0, 0.0),
                skill_id=f"WUXING_{elem}",
                animation_state="DEATH",
            )
            if info["is_fox"]:
                self._record_fox_state("DEATH", 3, 2, ev["event_id"])
                self.play_fox_audio("FOX_DEATH", event_id=ev["event_id"], vol=0.88)
        else:
            info["state"] = "HIT_REACT"
            info["state_t"] = 0.0
            info["state_dur"] = 0.62
            info["hit_flash"] = 1.0
            ev = self.emit_structured_event(
                "ENTITY_HIT_REACT",
                source_id="HERO_DAOJIAN",
                target_id="ENEMY_FOX_SPIRIT" if info["is_fox"] else f"ENEMY_SLOT_{slot}",
                position=pos,
                direction=(1.0, 0.0, 0.0),
                skill_id=f"WUXING_{elem}",
                animation_state="HIT_REACT",
            )
            if info["is_fox"]:
                self._record_fox_state("HIT_REACT", 3, 0, ev["event_id"])
                self.play_fox_audio("FOX_HIT", event_id=ev["event_id"], vol=0.84)

    def spawn_hero_wuxing_burst(self, target_pos: Any, elem: str) -> None:
        if self.vfx_hero_slash is None:
            return
        tx = float(target_pos[0]) if isinstance(target_pos, tuple) else float(target_pos.x)
        tz = float(target_pos[2]) if isinstance(target_pos, tuple) else float(target_pos.z)
        mid = self._get_or_make_mid("hero_slash", self.vfx_hero_slash, f"{MAT_PKG}/MI_P13_FoxFire_VFX")
        tint = WUXING_TINTS.get(str(elem).upper(), WUXING_TINTS["METAL"])
        self._set_mid_params(mid, col=0, row=1, num_cols=4.0, num_rows=2.0, aura_tint=tint, aura_intensity=0.85, alpha_scale=1.0, glow_boost=1.35)
        try:
            self.vfx_hero_slash.set_actor_hidden_in_game(False)
            self.vfx_hero_slash.set_actor_location(unreal.Vector(tx, 26.0, tz + 10.0), False, False)
            self.vfx_hero_slash.set_actor_scale3d(unreal.Vector(1.5, 1.5, 1.0))
        except Exception:
            pass
        self.active_hero_slash_fx = {"t": 0.0, "dur": 0.48, "x": tx, "z": tz + 10.0, "tint": tint}

    def trigger_hero_action(self, state: str) -> None:
        self.hero_state["state"] = state
        self.hero_state["timer"] = 0.55
        if state == "HIT_REACT":
            self.hero_state["hit_flash"] = 0.92

    def _hide_foxfire_vfx(self) -> None:
        for orb in self.vfx_orbs:
            if orb is not None:
                try:
                    orb.set_actor_hidden_in_game(True)
                    orb.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
                except Exception:
                    pass
        for va in (self.vfx_proj, self.vfx_impact, self.vfx_hero_slash):
            if va is not None:
                try:
                    va.set_actor_hidden_in_game(True)
                    va.set_actor_location(unreal.Vector(0.0, 0.0, -1100.0), False, False)
                except Exception:
                    pass
        if self.fox_light is not None:
            try:
                self.fox_light.point_light_component.set_intensity(0.0)
            except Exception:
                pass
        self.active_foxfire_fx = None

    def _tick_foxfire_vfx(self, dt: float) -> None:
        fx = self.active_foxfire_fx
        if fx is None:
            return
        fx["t"] += dt
        t = fx["t"]
        src, ctrl, dst = fx["src"], fx["ctrl"], fx["dst"]

        # STAGE 1: PREP (0.00s .. 0.36s) — 3 animated cyan-gold fox-fire orbs spiral around Fox Spirit's bronze bell!
        if t < 0.36:
            p = t / 0.36
            radius = 68.0 * (1.0 - 0.55 * p)
            for oi, orb in enumerate(self.vfx_orbs):
                if orb is None:
                    continue
                ang = t * 9.5 + oi * (2.0 * math.pi / 3.0)
                ox = src[0] + math.cos(ang) * radius
                oz = src[2] + math.sin(ang) * radius * 0.72
                sc = 0.45 + 0.55 * p
                try:
                    orb.set_actor_hidden_in_game(False)
                    orb.set_actor_location(unreal.Vector(ox, 28.0, oz), False, False)
                    orb.set_actor_scale3d(unreal.Vector(sc, sc, 1.0))
                except Exception:
                    pass
                self._set_mid_params(
                    self.mids.get(f"fox_orb_{oi}"),
                    col=int(t * 14.0 + oi) % 4, row=0, num_cols=4.0, num_rows=2.0,
                    alpha_scale=min(1.0, p * 1.8), glow_boost=1.55,
                )
            if self.fox_light is not None:
                try:
                    self.fox_light.set_actor_location(unreal.Vector(src[0], 65.0, src[2]), False, False)
                    self.fox_light.point_light_component.set_intensity(16.0 * p)
                except Exception:
                    pass

        # STAGE 2: FORMATION & CURVED BEZIER TRAJECTORY (0.36s .. 0.82s)
        elif t < 0.82:
            if not fx["spawn_sfx_done"]:
                fx["spawn_sfx_done"] = True
                ev_sp = self.emit_structured_event(
                    "FOX_FIRE_PROJECTILE_LAUNCH",
                    source_id="ENEMY_FOX_SPIRIT",
                    target_id="HERO_DAOJIAN",
                    position=src,
                    direction=fx["dir"],
                    skill_id="SKILL_FOX_FIRE",
                    animation_state="ATTACK",
                )
                self.play_fox_audio("FOXFIRE_SPAWN", event_id=ev_sp["event_id"], vol=0.86)
            if t >= 0.44 and not fx["flight_sfx_done"]:
                fx["flight_sfx_done"] = True
                self.play_fox_audio("FOXFIRE_FLIGHT", event_id="FOX_FLIGHT", vol=0.76)

            p = (t - 0.36) / 0.46
            u = 1.0 - p
            # Quadratic Bezier curve: B(p) = (1-p)^2*src + 2(1-p)p*ctrl + p^2*dst
            bx = u * u * src[0] + 2.0 * u * p * ctrl[0] + p * p * dst[0]
            bz = u * u * src[2] + 2.0 * u * p * ctrl[2] + p * p * dst[2]

            if self.vfx_proj is not None:
                try:
                    self.vfx_proj.set_actor_hidden_in_game(False)
                    self.vfx_proj.set_actor_location(unreal.Vector(bx, 30.0, bz), False, False)
                    sc_x = 1.75 + 0.40 * math.sin(p * math.pi)
                    self.vfx_proj.set_actor_scale3d(unreal.Vector(sc_x, 1.45, 1.0))
                except Exception:
                    pass
                self._set_mid_params(
                    self.mids.get("fox_proj"),
                    col=int((t - 0.36) * 16.0) % 4, row=0, num_cols=4.0, num_rows=2.0,
                    alpha_scale=1.0, glow_boost=1.75,
                )
            # Trailing 3 ghost orbs follow gracefully behind the main Fox-Fire comet!
            for oi, orb in enumerate(self.vfx_orbs):
                if orb is None:
                    continue
                pt = max(0.0, p - (oi + 1) * 0.09)
                ut = 1.0 - pt
                ox = ut * ut * src[0] + 2.0 * ut * pt * ctrl[0] + pt * pt * dst[0]
                oz = ut * ut * src[2] + 2.0 * ut * pt * ctrl[2] + pt * pt * dst[2] + math.sin(t * 14.0 + oi * 2.1) * 14.0
                sc = max(0.35, 0.85 - oi * 0.18)
                try:
                    orb.set_actor_hidden_in_game(False)
                    orb.set_actor_location(unreal.Vector(ox, 28.0, oz), False, False)
                    orb.set_actor_scale3d(unreal.Vector(sc, sc * 0.85, 1.0))
                except Exception:
                    pass
                self._set_mid_params(
                    self.mids.get(f"fox_orb_{oi}"),
                    col=int(t * 14.0 + oi) % 4, row=0, num_cols=4.0, num_rows=2.0,
                    alpha_scale=0.82 - oi * 0.18, glow_boost=1.50,
                )
            if self.fox_light is not None:
                try:
                    self.fox_light.set_actor_location(unreal.Vector(bx, 68.0, bz), False, False)
                    self.fox_light.point_light_component.set_intensity(24.0)
                except Exception:
                    pass

        # STAGE 3 & 4: IMPACT BURST + HERO HIT-REACT + CALLIGRAPHIC DISSIPATION (0.82s .. 1.38s)
        elif t < 1.38:
            if not fx["impact_done"]:
                fx["impact_done"] = True
                if self.vfx_proj is not None:
                    try:
                        self.vfx_proj.set_actor_hidden_in_game(True)
                    except Exception:
                        pass
                for orb in self.vfx_orbs:
                    if orb is not None:
                        try:
                            orb.set_actor_hidden_in_game(True)
                        except Exception:
                            pass
                ev_imp = self.emit_structured_event(
                    "FOX_FIRE_IMPACT",
                    source_id="ENEMY_FOX_SPIRIT",
                    target_id="HERO_DAOJIAN",
                    position=dst,
                    direction=fx["dir"],
                    skill_id="SKILL_FOX_FIRE",
                    animation_state="IMPACT",
                )
                self.play_fox_audio("FOXFIRE_IMPACT", event_id=ev_imp["event_id"], vol=0.92)
                self.trigger_hero_action("HIT_REACT")
                if self.niagara_burst is not None and self.world is not None:
                    try:
                        unreal.NiagaraFunctionLibrary.spawn_system_at_location(
                            self.world, self.niagara_burst, unreal.Vector(dst[0], 24.0, dst[2]),
                            unreal.Rotator(0.0, 0.0, 0.0), unreal.Vector(1.15, 1.15, 1.15), True, True,
                        )
                    except Exception:
                        pass

            p = (t - 0.82) / 0.56
            col_imp = min(3, int(p * 4.0))
            sc_imp = 1.35 + 1.65 * (p ** 0.72)
            alpha_imp = max(0.0, 1.0 - max(0.0, (p - 0.45) / 0.55) ** 1.3)
            if self.vfx_impact is not None:
                try:
                    self.vfx_impact.set_actor_hidden_in_game(False)
                    self.vfx_impact.set_actor_location(unreal.Vector(dst[0], 32.0, dst[2]), False, False)
                    self.vfx_impact.set_actor_scale3d(unreal.Vector(sc_imp, sc_imp, 1.0))
                except Exception:
                    pass
                self._set_mid_params(
                    self.mids.get("fox_impact"),
                    col=col_imp, row=1, num_cols=4.0, num_rows=2.0,
                    alpha_scale=alpha_imp, glow_boost=1.65 * (1.0 - 0.45 * p),
                )
            if self.fox_light is not None:
                try:
                    self.fox_light.set_actor_location(unreal.Vector(dst[0], 68.0, dst[2]), False, False)
                    self.fox_light.point_light_component.set_intensity(max(0.0, 28.0 * (1.0 - p)))
                except Exception:
                    pass
            if p >= 0.75 and not fx["dissipate_logged"]:
                fx["dissipate_logged"] = True
                self.emit_structured_event(
                    "FOX_FIRE_DISSIPATE",
                    source_id="ENEMY_FOX_SPIRIT",
                    target_id="HERO_DAOJIAN",
                    position=dst,
                    direction=fx["dir"],
                    skill_id="SKILL_FOX_FIRE",
                    animation_state="DISSIPATE",
                )
        else:
            self._hide_foxfire_vfx()

    def tick(self, dt: float) -> None:
        t_now = float(getattr(self.rt, "elapsed_time", 0.0))
        self.sync_backdrop_full_bleed()

        # 1. Animate Gongbi Hero (breathing + lunge dash + shield aura + HitFlash recoil)
        if self.hero_actor is not None:
            self.hero_state["hit_flash"] = max(0.0, self.hero_state["hit_flash"] - dt * 3.4)
            if self.hero_state["timer"] > 0.0:
                self.hero_state["timer"] = max(0.0, self.hero_state["timer"] - dt)
                if self.hero_state["timer"] <= 0.0:
                    self.hero_state["state"] = "IDLE"
            bx, by, bz = self.hero_base_pos
            recoil_x = -float(getattr(self.rt, "hero_recoil", 0.0)) * 32.0
            dash_x = 0.0
            hd = getattr(self.rt, "hero_dash", None)
            if hd is not None:
                p = min(1.0, float(hd.get("t", 0.0)) / max(0.01, float(hd.get("duration", 0.34)) + 0.06))
                dash_x = math.sin(p * math.pi) * 115.0
            breathe = 1.0 + 0.014 * math.sin(t_now * 2.6)
            try:
                self.hero_actor.set_actor_location(unreal.Vector(bx + recoil_x + dash_x, by, bz), False, False)
                self.hero_actor.set_actor_scale3d(unreal.Vector(2.32, 2.32 * breathe, 1.0))
            except Exception:
                pass
            shd = int(getattr(self.rt, "hero_shield", 0))
            aura_i = (0.14 + 0.08 * math.sin(t_now * 4.2)) if shd > 0 else 0.0
            self._set_mid_params(
                self.mids.get("hero"),
                hit_flash=self.hero_state["hit_flash"],
                aura_intensity=aura_i,
                aura_tint=(0.45, 0.84, 0.94, 1.0),
            )

        # 2. Animate All Enemy Slots + 16-Frame 「荒祠狐魅」 State Machine + Layered Spirit Tail
        for enm in getattr(self.rt, "enemies", []):
            slot = int(enm["slot"])
            info = self.enemy_slots.get(slot)
            if info is None:
                continue
            if enm.get("hp", 1) <= 0 and not info["dead"]:
                self.trigger_enemy_hit_or_death(slot, killed=True)

            info["hit_flash"] = max(0.0, info["hit_flash"] - dt * 3.2)
            info["state_t"] += dt
            st = info["state"]
            bx, by, bz = info["base_pos"]
            sc = info["base_scale"]

            row, col = 0, 0
            alpha_sc = 1.0
            aura_i = 0.0
            off_x = float(enm.get("recoil", 0.0)) * 34.0
            off_z = 0.0
            breathe = 1.0 + 0.016 * math.sin(t_now * 2.9 + slot * 1.1)

            if info["is_fox"]:
                if st == "DEATH":
                    info["death_t"] += dt
                    row = 3
                    if info["death_t"] < 0.62:
                        col = 2  # DeathKneel
                        alpha_sc = 1.0
                    else:
                        col = 3  # DeathDissolve into ink smoke & fur tufts
                        p_fade = min(1.0, (info["death_t"] - 0.62) / 1.15)
                        alpha_sc = max(0.0, 1.0 - p_fade ** 1.35)
                        off_z = p_fade * 14.0
                    aura_i = 0.22 * alpha_sc
                elif st == "HIT_REACT":
                    row = 3
                    col = 0 if info["state_t"] < 0.24 else 1
                    off_x += (1.0 - min(1.0, info["state_t"] / 0.35)) * 28.0
                    if info["state_t"] >= info["state_dur"]:
                        info["state"] = "IDLE"
                        info["state_t"] = 0.0
                elif st == "ATTACK":
                    row = 2
                    t_a = info["state_t"]
                    if t_a < 0.28:
                        col = 0  # Deep predatory coil wind-up!
                        off_x += 18.0 * (t_a / 0.28)
                    elif t_a < 0.56:
                        col = 1  # Sweeping Fox-Fire Crescent Lunge!
                        p_l = (t_a - 0.28) / 0.28
                        off_x -= math.sin(p_l * math.pi * 0.85) * 92.0
                        off_z += math.sin(p_l * math.pi) * 18.0
                    elif t_a < 0.92:
                        col = 2  # Two-handed Bronze Bell Spirit Flame Burst!
                        off_x -= 48.0 * (1.0 - (t_a - 0.56) / 0.36)
                    else:
                        col = 3  # Poised smoke-trailing follow-through!
                    aura_i = 0.07 + 0.04 * math.sin(t_now * 10.0)
                    if t_a >= info["state_dur"]:
                        info["state"] = "IDLE"
                        info["state_t"] = 0.0
                elif st == "OBSERVE":
                    row = 1
                    # Smooth 4-frame progression: Observe_0 -> Observe_1 -> CastPrep_2 -> CastPeak_3
                    col = min(3, int(info["state_t"] / 0.34))
                    aura_i = 0.04 + 0.05 * (col / 3.0) * (0.6 + 0.4 * math.sin(t_now * 7.5))
                    if info["state_t"] >= info["state_dur"] and self.active_foxfire_fx is None:
                        # Hold menacing CastPeak while telegraphing FOX_FIRE intent, else settle to Idle
                        if enm.get("intent_type") not in {"FOX_FIRE", "HEAVY"}:
                            info["state"] = "IDLE"
                            info["state_t"] = 0.0
                else:
                    row = 0
                    # Smooth 4-frame Idle breathing cycle (0 -> 1 -> 2 -> 3 @ ~3.8 fps)
                    col = int(t_now * 3.8) % 4
                    aura_i = 0.015 + 0.01 * math.sin(t_now * 3.1)
                    # Subtle ambient silk/bell idle rustle every ~6.5s (only while alive in Idle!)
                    self.idle_rustle_cooldown -= dt
                    if self.idle_rustle_cooldown <= 0.0:
                        self.idle_rustle_cooldown = 6.8
                        self.play_fox_audio("FOX_IDLE", event_id="IDLE_CYCLE", vol=0.45)

                if (row != info["frame_row"]) or (col != info["frame_col"]):
                    info["frame_row"] = row
                    info["frame_col"] = col
                    self._record_fox_state(st, row, col)

                self._set_mid_params(
                    info["mid"],
                    col=col, row=row, num_cols=4.0, num_rows=4.0,
                    hit_flash=info["hit_flash"],
                    aura_intensity=aura_i,
                    aura_tint=WUXING_TINTS["FOX_FIRE"],
                    alpha_scale=alpha_sc,
                )

                # Drive Physically Layered Back Spirit Tail (continuous 60Hz organic harmonic sway!)
                if self.tail_actor is not None:
                    sway_x = math.sin(t_now * 2.5) * 9.0 + math.sin(t_now * 5.1) * 3.5
                    sway_z = math.cos(t_now * 2.1) * 7.0 + (18.0 if st in {"OBSERVE", "ATTACK"} else 0.0)
                    tail_sc = 1.68 if st in {"OBSERVE", "ATTACK"} else 1.56
                    tail_a = (0.64 if st in {"OBSERVE", "ATTACK"} else 0.44) * alpha_sc
                    try:
                        self.tail_actor.set_actor_hidden_in_game(alpha_sc <= 0.02)
                        self.tail_actor.set_actor_location(
                            unreal.Vector(bx + off_x + 52.0 + sway_x, by - 16.0, bz - 24.0 + off_z + sway_z),
                            False, False,
                        )
                        self.tail_actor.set_actor_scale3d(unreal.Vector(tail_sc, tail_sc, 1.0))
                    except Exception:
                        pass
                    self._set_mid_params(
                        info["tail_mid"],
                        alpha_scale=tail_a,
                        hit_flash=info["hit_flash"] * 0.5,
                        aura_intensity=0.14 if st in {"OBSERVE", "ATTACK"} else 0.04,
                        aura_tint=WUXING_TINTS["FOX_FIRE"],
                    )
            else:
                # Non-Fox Gongbi enemies (Jiangshi / PaintedSkin / TreeDemon / Boss)
                if info["dead"]:
                    info["death_t"] += dt
                    alpha_sc = max(0.0, 1.0 - min(1.0, info["death_t"] / 0.95))
                lunge_x = -math.sin(min(1.0, float(enm.get("lunge", 0.0))) * math.pi) * 76.0
                off_x += lunge_x
                self._set_mid_params(
                    info["mid"],
                    hit_flash=info["hit_flash"],
                    alpha_scale=alpha_sc,
                    aura_intensity=0.22 if (getattr(self.rt, "boss_enraged", False) and "BOSS" in info["name"]) else 0.0,
                    aura_tint=(0.95, 0.22, 0.16, 1.0),
                )

            if info["actor"] is not None:
                try:
                    info["actor"].set_actor_hidden_in_game(alpha_sc <= 0.01)
                    info["actor"].set_actor_location(unreal.Vector(bx + off_x, by, bz + off_z), False, False)
                    info["actor"].set_actor_scale3d(unreal.Vector(sc, sc * breathe, 1.0))
                except Exception:
                    pass
            if info["shadow"] is not None:
                try:
                    info["shadow"].set_actor_hidden_in_game(alpha_sc <= 0.05)
                    shx, shy, shz = info["shadow_pos"]
                    info["shadow"].set_actor_location(unreal.Vector(shx + off_x, shy, shz), False, False)
                except Exception:
                    pass

        # 3. Tick 4-Stage Fox-Fire Skill VFX
        self._tick_foxfire_vfx(dt)

        # 4. Tick Hero WuXing Impact Burst VFX
        if self.active_hero_slash_fx is not None and self.vfx_hero_slash is not None:
            hs = self.active_hero_slash_fx
            hs["t"] += dt
            p = hs["t"] / hs["dur"]
            if p >= 1.0:
                try:
                    self.vfx_hero_slash.set_actor_hidden_in_game(True)
                except Exception:
                    pass
                self.active_hero_slash_fx = None
            else:
                col_h = min(3, int(p * 4.0))
                sc_h = 1.2 + 1.45 * p
                self._set_mid_params(
                    self.mids.get("hero_slash"),
                    col=col_h, row=1, num_cols=4.0, num_rows=2.0,
                    aura_tint=hs["tint"], aura_intensity=0.75 * (1.0 - p),
                    alpha_scale=max(0.0, 1.0 - p ** 1.3),
                )
                try:
                    self.vfx_hero_slash.set_actor_scale3d(unreal.Vector(sc_h, sc_h, 1.0))
                except Exception:
                    pass
