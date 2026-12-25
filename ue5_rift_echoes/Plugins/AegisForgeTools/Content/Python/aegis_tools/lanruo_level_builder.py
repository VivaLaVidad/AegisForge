"""UE 5.9 Editor Scene Builder generating /Game/RiftTable/Maps/L_LanruoCourtyard_VS from validated LevelSpec.

Safety invariants:
- Strictly refuses to overwrite `/Game/RiftTable/Maps/L_RiftTable_Main`.
- Re-validates all 10 deterministic LevelSpec constraints before modifying UE 5.9.
- Captures pre-build state & backup bytes for exact rollback if post-build verification fails.
- Writes auditable `ue5_scene_build_report.json` with before/after actor inventory & `.umap` SHA-256.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import unreal

from aegis_tools.level_authoring import LevelSpec, validate_level_spec
from aegis_tools.rift_table_game import wire_world_gamemode
from aegis_tools.runtime_release_adapter import RuntimeContentRegistry

PROTECTED_OFFICIAL_MAPS = frozenset({"/Game/RiftTable/Maps/L_RiftTable_Main", "/Game/AegisForge/Maps/L_CopperForge_5x7"})


def _spawn_static_mesh(
    actor_sub: Any,
    mesh: Any,
    material: Any,
    label: str,
    loc: tuple[float, float, float],
    *,
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0),
    tags: list[str] | None = None,
    no_collision: bool = False,
) -> Any:
    actor = actor_sub.spawn_actor_from_class(
        unreal.StaticMeshActor,
        unreal.Vector(float(loc[0]), float(loc[1]), float(loc[2])),
        unreal.Rotator(roll=float(rot[2]), pitch=float(rot[0]), yaw=float(rot[1])),
    )
    actor.set_actor_label(label)
    actor.set_actor_scale3d(unreal.Vector(float(scale[0]), float(scale[1]), float(scale[2])))
    smc = actor.static_mesh_component
    smc.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    if mesh is not None:
        smc.set_static_mesh(mesh)
    if material is not None:
        smc.set_material(0, material)
    if no_collision:
        smc.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    if tags:
        actor.tags = [unreal.Name(t) for t in tags]
    return actor


def build_level_from_spec(
    spec_path: Path,
    report_out_path: Path,
) -> dict[str, Any]:
    """Generate and save a playable UE 5.9 level strictly from a validated LevelSpec JSON."""
    project_dir = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
    content_root = project_dir / "Content"

    raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec = LevelSpec.from_dict(raw_spec)

    if spec.map_package_path in PROTECTED_OFFICIAL_MAPS:
        raise RuntimeError(f"Refusing to overwrite protected official map: {spec.map_package_path}")

    reg = RuntimeContentRegistry(project_dir=project_dir)
    rel_res = reg.load_active_release()
    if not rel_res.ok:
        raise RuntimeError(f"Active M1 release verification failed: {rel_res.to_log_dict()}")

    val_report = validate_level_spec(
        spec,
        content_root=content_root,
        release_waves=reg.export_runtime_waves(),
    )
    if not val_report.passed:
        raise RuntimeError(f"LevelSpec failed deterministic validation: {val_report.to_dict()}")

    rel_umap = spec.map_package_path[len("/Game/") :] + ".umap"
    umap_disk_path = content_root / rel_umap
    before_exists = umap_disk_path.is_file()
    before_bytes = umap_disk_path.read_bytes() if before_exists else None
    before_sha256 = hashlib.sha256(before_bytes).hexdigest() if before_bytes is not None else None

    actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    asset_sub = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)

    try:
        if asset_sub.does_asset_exist(spec.map_package_path):
            ok_load = level_sub.load_level(spec.map_package_path)
            if not ok_load:
                raise RuntimeError(f"LevelEditorSubsystem.load_level failed for {spec.map_package_path}")
            for existing in list(actor_sub.get_all_level_actors()):
                cls_name = existing.get_class().get_name()
                if cls_name not in {
                    "WorldSettings",
                    "Brush",
                    "DefaultPhysicsVolume",
                    "GameplayDebuggerCategoryReplicator",
                }:
                    try:
                        actor_sub.destroy_actor(existing)
                    except Exception:
                        pass
        else:
            ok_new = level_sub.new_level(spec.map_package_path)
            if not ok_new:
                raise RuntimeError(f"LevelEditorSubsystem.new_level failed for {spec.map_package_path}")

        plane_mesh = asset_sub.load_asset("/Engine/BasicShapes/Plane")
        mat_playmat = asset_sub.load_asset("/Game/RiftTable/Materials/MI_TablePlaymat")
        mat_backdrop = asset_sub.load_asset("/Game/RiftTable/Materials/MI_LiaozhaiBackdrop")
        mat_card_back = asset_sub.load_asset("/Game/RiftTable/Materials/MI_CardBack")
        mat_ember = asset_sub.load_asset("/Game/RiftTable/Materials/MI_CARD_EmberSlash") or mat_card_back
        mat_shield_vfx = asset_sub.load_asset("/Game/RiftTable/Materials/MI_VFX_BaguaShield")
        mat_slash_vfx = asset_sub.load_asset("/Game/RiftTable/Materials/MI_VFX_SlashMetal")
        mat_boss = asset_sub.load_asset("/Game/RiftTable/Materials/MI_CHAR_BlackMountainBoss")
        mat_crystal_on = asset_sub.load_asset("/Game/RiftTable/Materials/MI_CrystalOn") or mat_ember
        mesh_table_frame = asset_sub.load_asset("/Game/RiftTable/Meshes/SM_TableFrame")
        mesh_backdrop_wall = asset_sub.load_asset("/Game/RiftTable/Meshes/SM_BackdropWall")
        mesh_crystal = asset_sub.load_asset("/Game/RiftTable/Meshes/SM_ManaCrystal")
        mesh_pedestal = asset_sub.load_asset("/Game/RiftTable/Meshes/SM_SpritePedestal")

        spawned_records: list[dict[str, Any]] = []

        def _rec(label: str, kind: str, loc: tuple[float, float, float], asset: str) -> None:
            spawned_records.append(
                {
                    "actor_label": label,
                    "kind": kind,
                    "location": {"x": loc[0], "y": loc[1], "z": loc[2]},
                    "asset": asset,
                }
            )

        # 1. Lanruo Courtyard Arena Playmat, Frame & Moonlit Backdrop
        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            mat_playmat,
            "TABLE_Playmat",
            (0.0, 0.0, 0.0),
            scale=(14.4, 9.2, 1.0),
            tags=["LanruoCourtyard", "Playmat"],
        )
        _rec("TABLE_Playmat", "ARENA_FLOOR", (0.0, 0.0, 0.0), "/Game/RiftTable/Materials/MI_TablePlaymat")

        if mesh_table_frame is not None:
            _spawn_static_mesh(
                actor_sub,
                mesh_table_frame,
                None,
                "TABLE_Frame",
                (0.0, 0.0, -6.0),
                scale=(1.05, 1.05, 1.0),
                tags=["LanruoCourtyard", "ArenaBorder"],
            )
            _rec("TABLE_Frame", "ARENA_BORDER", (0.0, 0.0, -6.0), "/Game/RiftTable/Meshes/SM_TableFrame")

        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            mat_backdrop,
            "BG_LiaozhaiLanruoTemple",
            (0.0, -1180.0, 440.0),
            rot=(0.0, 0.0, 76.0),
            scale=(33.6, 18.9, 1.0),
            tags=["LanruoCourtyard", "Backdrop"],
            no_collision=True,
        )
        _rec("BG_LiaozhaiLanruoTemple", "BACKDROP", (0.0, -1180.0, 440.0), "/Game/RiftTable/Materials/MI_LiaozhaiBackdrop")

        if mesh_backdrop_wall is not None:
            _spawn_static_mesh(
                actor_sub,
                mesh_backdrop_wall,
                None,
                "BG_LanruoCourtyardWall",
                (0.0, -1260.0, -80.0),
                scale=(1.15, 1.0, 1.1),
                tags=["LanruoCourtyard", "BackdropWall"],
            )
            _rec("BG_LanruoCourtyardWall", "BACKDROP_WALL", (0.0, -1260.0, -80.0), "/Game/RiftTable/Meshes/SM_BackdropWall")

        # 2. Region Markers (Entrance / CombatArena / RewardSanctum / ExitGate)
        for reg_def in spec.region_definitions:
            pos = (reg_def.center.x, reg_def.center.y, reg_def.center.z)
            _spawn_static_mesh(
                actor_sub,
                mesh_pedestal,
                None,
                reg_def.region_id,
                (pos[0], pos[1], -12.0),
                scale=(0.75, 0.75, 0.35),
                tags=["LevelRegion", f"RegionRole_{reg_def.role}", reg_def.region_id],
                no_collision=True,
            )
            _rec(reg_def.region_id, f"REGION_{reg_def.role}", pos, "/Game/RiftTable/Meshes/SM_SpritePedestal")

        # 3. Player Spawn + HD-2.5D Hero Pawn & Pedestal
        ps = spec.player_spawn
        p_loc = (ps.position.x, ps.position.y, ps.position.z)
        hero_mat = asset_sub.load_asset(ps.sprite_material)
        _spawn_static_mesh(
            actor_sub,
            mesh_pedestal,
            None,
            "PED_HERO",
            (p_loc[0], p_loc[1], 1.0),
            scale=(1.08, 1.08, 1.08),
            tags=["RiftHeroPedestal"],
        )
        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            hero_mat,
            ps.actor_label,
            p_loc,
            rot=(0.0, 0.0, 76.0),
            scale=(3.55, 3.55, 1.0),
            tags=["RiftHero", "HD25D", ps.spawn_id],
        )
        _rec(ps.actor_label, "PLAYER_SPAWN", p_loc, ps.sprite_material)

        # 4. Enemy Spawns (Slots 0..1 from LevelSpec + Slot 2 Boss Reserve)
        for esp in spec.enemy_spawns:
            e_loc = (esp.position.x, esp.position.y, esp.position.z)
            e_mat = asset_sub.load_asset(esp.sprite_material)
            slot_n = esp.enemy_slot if esp.enemy_slot is not None else 0
            _spawn_static_mesh(
                actor_sub,
                mesh_pedestal,
                None,
                f"PED_ENEMY_{slot_n}",
                (e_loc[0], e_loc[1], 1.0),
                scale=(1.05, 1.05, 1.05),
                tags=["RiftEnemyPedestal"],
            )
            _spawn_static_mesh(
                actor_sub,
                plane_mesh,
                e_mat,
                esp.actor_label,
                e_loc,
                rot=(0.0, 0.0, 76.0),
                scale=(3.35 if slot_n == 0 else 3.20, 3.35 if slot_n == 0 else 3.20, 1.0),
                tags=["RiftEnemy", esp.actor_label, "HD25D", esp.spawn_id],
            )
            _rec(esp.actor_label, "ENEMY_SPAWN", e_loc, esp.sprite_material)

        # Reserve Boss Slot 2 (hidden under table until Boss wave, required by RiftTableRuntime)
        _spawn_static_mesh(actor_sub, mesh_pedestal, None, "PED_ENEMY_2", (215.0, -75.0, -520.0), scale=(1.35, 1.35, 1.35), tags=["RiftEnemyPedestal"])
        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            mat_boss,
            "ENEMY_SLOT_2",
            (215.0, -75.0, -520.0),
            rot=(0.0, 0.0, 76.0),
            scale=(4.35, 4.35, 1.0),
            tags=["RiftEnemy", "ENEMY_SLOT_2", "HD25D"],
        )

        # Combat VFX Planes + 4 Energy Crystals + 3D Hand/Reward Card Slots (for full PIE compatibility)
        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            mat_shield_vfx,
            "FX_HeroShieldDome",
            (-320.0, 48.0, -500.0),
            rot=(0.0, 0.0, 76.0),
            scale=(3.95, 3.95, 1.0),
            tags=["RiftFX", "BaguaShieldVFX"],
            no_collision=True,
        )
        _spawn_static_mesh(
            actor_sub,
            plane_mesh,
            mat_slash_vfx,
            "FX_VFXBurstPlane",
            (0.0, 0.0, -500.0),
            rot=(0.0, 0.0, 76.0),
            scale=(3.8, 3.8, 1.0),
            tags=["RiftFX", "CombatBurstVFX"],
            no_collision=True,
        )
        for ci in range(4):
            _spawn_static_mesh(
                actor_sub,
                mesh_crystal,
                mat_crystal_on,
                f"ENERGY_CRYSTAL_{ci}",
                (-380.0 + ci * 42.0, 215.0, 24.0),
                scale=(0.85, 0.85, 0.85),
                tags=["RiftCrystal", f"Crystal_{ci}"],
            )
        for hi in range(7):
            _spawn_static_mesh(
                actor_sub,
                plane_mesh,
                mat_ember,
                f"CARD_HAND_{hi}",
                (-360.0 + hi * 120.0, 325.0, -420.0),
                rot=(0.0, 0.0, 48.0),
                scale=(1.14, 1.68, 1.0),
                tags=["RiftCard", f"HandSlot_{hi}"],
            )
        for ri in range(4):
            _spawn_static_mesh(
                actor_sub,
                plane_mesh,
                mat_card_back,
                f"CARD_REWARD_{ri}",
                (-270.0 + ri * 180.0, 180.0, -480.0),
                rot=(0.0, 0.0, 48.0),
                scale=(1.42, 2.10, 1.0),
                tags=["RiftReward", f"RewardSlot_{ri}"],
            )

        # 5. Interaction Points from LevelSpec
        for ip in spec.interaction_points:
            ip_mesh = asset_sub.load_asset(ip.mesh_asset)
            ip_loc = (ip.position.x, ip.position.y, ip.position.z)
            _spawn_static_mesh(
                actor_sub,
                ip_mesh,
                None,
                ip.actor_label,
                ip_loc,
                scale=ip.scale,
                tags=["LevelInteraction", ip.kind, ip.point_id, ip.region_id],
            )
            _rec(ip.actor_label, f"INTERACTION_{ip.kind}", ip_loc, ip.mesh_asset)

        # 6. Props from LevelSpec
        for prop in spec.props:
            p_mesh = asset_sub.load_asset(prop.mesh_asset)
            p_mat = asset_sub.load_asset(prop.material_override) if prop.material_override else None
            p_loc = (prop.position.x, prop.position.y, prop.position.z)
            _spawn_static_mesh(
                actor_sub,
                p_mesh,
                p_mat,
                prop.actor_label,
                p_loc,
                rot=(0.0, prop.rotation_yaw, 0.0),
                scale=prop.scale,
                tags=["LevelProp", prop.prop_id],
            )
            _rec(prop.actor_label, "PROP", p_loc, prop.mesh_asset)

        # 7. Moonlit Lanruo Courtyard Lighting, Fog, PostProcess & Main Camera
        key = actor_sub.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 900), unreal.Rotator(0, -52, 42))
        key.set_actor_label("LIGHT_CandleKey")
        key.light_component.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
        key.light_component.set_intensity(1.25)
        key.light_component.set_light_color(unreal.LinearColor(0.76, 0.86, 1.0, 1.0))

        sky = actor_sub.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 960), unreal.Rotator(0, 0, 0))
        sky.set_actor_label("LIGHT_CoolRimSky")
        sky.light_component.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
        sky.light_component.set_intensity(0.38)
        sky.light_component.set_light_color(unreal.LinearColor(0.24, 0.42, 0.56, 1.0))

        fog = actor_sub.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0, 0, -140), unreal.Rotator(0, 0, 0))
        fog.set_actor_label("FOG_LanruoTwilight")
        fog.component.set_fog_density(0.004)
        fog.component.set_fog_inscattering_color(unreal.LinearColor(0.03, 0.06, 0.09, 1.0))

        for pl_label, pl_pos, pl_col, pl_int, pl_rad in [
            ("LIGHT_Brazier_NW", [-565, -330, 210], [1.0, 0.34, 0.14, 1.0], 15.0, 680.0),
            ("LIGHT_Brazier_NE", [415, -345, 210], [0.22, 0.94, 0.72, 1.0], 13.0, 680.0),
            ("LIGHT_CandlePool_L", [-580, 260, 140], [1.0, 0.62, 0.24, 1.0], 8.5, 480.0),
            ("LIGHT_CandlePool_R", [580, 260, 140], [0.34, 0.92, 0.78, 1.0], 8.5, 480.0),
            ("LIGHT_CenterTable", [0, -20, 380], [0.88, 0.86, 0.78, 1.0], 7.8, 660.0),
            ("FX_ImpactLight", [0, 0, -500], [1.0, 0.50, 0.12, 1.0], 0.0, 560.0),
        ]:
            pt = actor_sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*pl_pos), unreal.Rotator(0, 0, 0))
            pt.set_actor_label(pl_label)
            plc = pt.point_light_component
            plc.set_use_inverse_squared_falloff(False)
            plc.set_light_falloff_exponent(2.0)
            plc.set_attenuation_radius(pl_rad)
            plc.set_intensity(pl_int)
            plc.set_light_color(unreal.LinearColor(*pl_col))
            plc.set_cast_shadows(False)

        ppv = actor_sub.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
        if ppv:
            ppv.set_actor_label("PPV_LanruoCourtyardFilmic")
            ppv.set_editor_property("unbound", True)

        cam = actor_sub.spawn_actor_from_class(
            unreal.CameraActor,
            unreal.Vector(0.0, 960.0, 820.0),
            unreal.Rotator(roll=0.0, pitch=-38.0, yaw=-90.0),
        )
        cam.set_actor_label("CAM_Tabletop_Main")
        cam.camera_component.set_field_of_view(50.0)
        cam.camera_component.set_editor_property("constrain_aspect_ratio", False)
        _rec("CAM_Tabletop_Main", "CAMERA", (0.0, 960.0, 820.0), "CameraActor")

        try:
            ue_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
            ue_sub.set_level_viewport_camera_info(cam.get_actor_location(), cam.get_actor_rotation())
        except Exception:
            pass

        gm_wired = wire_world_gamemode()
        level_saved = bool(level_sub.save_current_level())
        if not level_saved or not umap_disk_path.is_file():
            raise RuntimeError(f"Failed saving generated level to {umap_disk_path}")

        all_world_labels = sorted(a.get_actor_label() for a in actor_sub.get_all_level_actors())
        required_labels = {
            "TABLE_Playmat",
            "HERO_PAWN",
            "ENEMY_SLOT_0",
            "ENEMY_SLOT_1",
            "ACT_ForgeAnvil",
            "ACT_EndTurnBell",
            "ACT_RewardAltar",
            "ACT_ExitGate",
            "CAM_Tabletop_Main",
        }
        missing = sorted(required_labels - set(all_world_labels))
        if missing:
            raise RuntimeError(f"Post-build verification missing required actors: {missing}")

        after_bytes = umap_disk_path.read_bytes()
        report = {
            "status": "PASS",
            "built_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "engine_version": str(unreal.SystemLibrary.get_engine_version()),
            "level_id": spec.level_id,
            "level_name": spec.level_name,
            "map_package_path": spec.map_package_path,
            "umap_disk_path": str(umap_disk_path),
            "umap_size_bytes": len(after_bytes),
            "before_exists": before_exists,
            "before_umap_sha256": before_sha256,
            "after_umap_sha256": hashlib.sha256(after_bytes).hexdigest(),
            "release_id": rel_res.active_release_id,
            "manifest_sha256": rel_res.manifest_sha256,
            "gamemode_wired": gm_wired,
            "level_saved": level_saved,
            "total_world_actors": len(all_world_labels),
            "spec_spawned_objects": len(spawned_records),
            "world_actor_labels": all_world_labels,
            "spawned_records": spawned_records,
            "validation_passed": val_report.passed,
        }
        report_out_path.parent.mkdir(parents=True, exist_ok=True)
        report_out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        unreal.log(
            f"[LanruoLevelBuilder] PASS: saved {spec.map_package_path} "
            f"({len(after_bytes)} bytes, {len(all_world_labels)} actors, sha={report['after_umap_sha256'][:16]})"
        )
        return report
    except Exception:
        # Roll back disk file to exact pre-build state if anything failed!
        if before_exists and before_bytes is not None:
            umap_disk_path.write_bytes(before_bytes)
        elif umap_disk_path.is_file():
            try:
                umap_disk_path.unlink()
            except OSError:
                pass
        raise


if __name__ == "__main__":
    _repo = Path(__file__).resolve().parents[6]
    _art = _repo / "artifacts" / "phase3_playable_vertical_slice"
    build_level_from_spec(
        spec_path=_art / "generated_level_spec.json",
        report_out_path=_art / "ue5_scene_build_report.json",
    )
