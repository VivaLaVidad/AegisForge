"""Phase 12.1 — UE 5.9 3D Character Gear/Demon Anatomy, Deep Mountain 3D Environment, 5-Element 3D VFX & Audio Builder.

Uses UE 5.9 GeometryScript (unreal.DynamicMesh) and M_RiftPBR_Master to sculpt & save:
  - 12 looping BGM/Ambience & 5-Element physical WAVs into /Game/RiftTable/Audio/
  - 10 PBR & Elemental MaterialInstances in /Game/RiftTable/Materials/
  - 9 Core Character 3D Socketed Gear / Demon Anatomy StaticMeshes (Hero, TreeDemon, BlackMountain P1/P2)
  - 5 Deep Mountain 3D Multi-Layer Environment StaticMeshes (Ruined Gate, Gnarled Pine, Stone Steps, Lantern, Ridge)
  - 5 WuXing 3D Skill Geometry StaticMeshes (Metal Arc, Wood Vines, Water Frost, Fire Plume, Earth Spikes)
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import unreal
from aegis_tools.rift_table_builder import (
    MAT_PKG,
    MESH_PKG,
    TEX_PKG,
    _new_dm,
    _opts,
    _save_dm,
    _subsystems,
    _xf,
    ensure_pbr_mi,
)

AUDIO_RAW_DIR = Path(r"D:\Workspace\AegisForge\ue5_rift_echoes\RawAssets\TabletopAudio")
AUDIO_PKG = "/Game/RiftTable/Audio"
OUT_MANIFEST = Path(r"D:\Workspace\AegisForge\artifacts\phase12_1\ue5_3d_assets_manifest.json")


def import_phase12_1_audio(asset_sub) -> list[str]:
    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    wanted = [
        "AMB_DeepMountainWind.wav",
        "BGM_NormalCombat.wav",
        "BGM_EliteCombat.wav",
        "BGM_BossPhase1.wav",
        "BGM_BossPhase2.wav",
        "SFX_Elem_Metal.wav",
        "SFX_Elem_Wood.wav",
        "SFX_Elem_Water.wav",
        "SFX_Elem_Fire.wav",
        "SFX_Elem_Earth.wav",
        "SFX_ShieldClang.wav",
        "SFX_BossHeavySlam.wav",
    ]
    tasks = []
    imported = []
    for fname in wanted:
        p = AUDIO_RAW_DIR / fname
        if not p.is_file():
            continue
        stem = p.stem
        t = unreal.AssetImportTask()
        t.filename = str(p).replace("\\", "/")
        t.destination_path = AUDIO_PKG
        t.destination_name = stem
        t.replace_existing = True
        t.automated = True
        t.save = True
        tasks.append(t)
        imported.append(f"{AUDIO_PKG}/{stem}")
    if tasks:
        asset_tools.import_asset_tasks(tasks)
    for pkg in imported:
        sw = asset_sub.load_asset(pkg)
        if sw is not None:
            stem = pkg.rsplit("/", 1)[-1]
            if stem.startswith("BGM_") or stem.startswith("AMB_"):
                try:
                    sw.set_editor_property("looping", True)
                except Exception:
                    pass
            asset_sub.save_loaded_asset(sw, only_if_is_dirty=False)
    return imported


def build_materials(asset_sub) -> dict[str, unreal.MaterialInstanceConstant]:
    pbr_master = asset_sub.load_asset(f"{MAT_PKG}/M_RiftPBR_Master")
    if pbr_master is None:
        raise RuntimeError("M_RiftPBR_Master not found!")
    wood_a, wood_n = f"{TEX_PKG}/T_PBR_Wood_Albedo", f"{TEX_PKG}/T_PBR_Wood_Normal"
    brass_a, brass_n = f"{TEX_PKG}/T_PBR_Brass_Albedo", f"{TEX_PKG}/T_PBR_Brass_Normal"
    stone_a, stone_n = f"{TEX_PKG}/T_PBR_Stone_Albedo", f"{TEX_PKG}/T_PBR_Stone_Normal"
    cloth_a, cloth_n = f"{TEX_PKG}/T_PBR_Cloth_Albedo", f"{TEX_PKG}/T_PBR_Cloth_Normal"

    mats = {
        "TAOIST_SILK": ensure_pbr_mi(
            pbr_master, "MI_P121_TaoistAzureSilk", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.84, 0.89, 0.92, 1.0], metallic=0.05, roughness=0.72,
            rim=[0.28, 0.45, 0.52, 1.0],
        ),
        "TAOIST_NAVY": ensure_pbr_mi(
            pbr_master, "MI_P121_TaoistInkNavy", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.12, 0.22, 0.34, 1.0], metallic=0.08, roughness=0.68,
            rim=[0.32, 0.56, 0.72, 1.0],
        ),
        "TREE_BARK": ensure_pbr_mi(
            pbr_master, "MI_P121_AncientTreeBark", albedo_tex=wood_a, normal_tex=wood_n,
            tint=[0.22, 0.26, 0.18, 1.0], metallic=0.02, roughness=0.90,
            rim=[0.16, 0.58, 0.34, 1.0],
        ),
        "TREE_MOSS_GLOW": ensure_pbr_mi(
            pbr_master, "MI_P121_TreeJadeSap", albedo_tex=wood_a, normal_tex=wood_n,
            tint=[0.18, 0.72, 0.44, 1.0], metallic=0.05, roughness=0.45,
            rim=[0.25, 0.95, 0.55, 1.0], emissive=[0.28, 1.35, 0.65, 1.0],
        ),
        "BOSS_OBSIDIAN": ensure_pbr_mi(
            pbr_master, "MI_P121_ObsidianWarlord", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.14, 0.13, 0.17, 1.0], metallic=0.78, roughness=0.38,
            rim=[0.42, 0.22, 0.18, 1.0],
        ),
        "BOSS_BLOODMOON": ensure_pbr_mi(
            pbr_master, "MI_P121_BloodMoonMolten", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.36, 0.06, 0.05, 1.0], metallic=0.82, roughness=0.32,
            rim=[1.60, 0.24, 0.14, 1.0], emissive=[1.85, 0.22, 0.10, 1.0],
        ),
        "BLOOD_BANNER": ensure_pbr_mi(
            pbr_master, "MI_P121_CrimsonSoulBanner", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.45, 0.05, 0.06, 1.0], metallic=0.05, roughness=0.78,
            rim=[1.10, 0.22, 0.12, 1.0], emissive=[0.55, 0.08, 0.05, 1.0],
        ),
        "MOSSY_BLUESTONE": ensure_pbr_mi(
            pbr_master, "MI_P121_MossyBluestone", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.20, 0.25, 0.26, 1.0], metallic=0.02, roughness=0.86,
            rim=[0.06, 0.12, 0.12, 1.0],
        ),
        "AGED_STONE": ensure_pbr_mi(
            pbr_master, "MI_P121_AncientTempleStone", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.30, 0.34, 0.34, 1.0], metallic=0.03, roughness=0.88,
            rim=[0.10, 0.16, 0.18, 1.0],
        ),
        "DARK_RIDGE": ensure_pbr_mi(
            pbr_master, "MI_P121_DistantMountainMist", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.10, 0.16, 0.20, 1.0], metallic=0.0, roughness=0.95,
            rim=[0.12, 0.26, 0.28, 1.0],
        ),
        "BRONZE": ensure_pbr_mi(
            pbr_master, "MI_P121_AntiquedBronze", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[0.84, 0.68, 0.36, 1.0], metallic=0.88, roughness=0.30,
            rim=[0.38, 0.28, 0.12, 1.0],
        ),
        "LANTERN_AMBER": ensure_pbr_mi(
            pbr_master, "MI_P121_WarmLanternCore", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.78, 0.36, 1.0], metallic=0.0, roughness=0.25,
            emissive=[2.4, 1.45, 0.45, 1.0],
        ),
        "TALISMAN_GOLD": ensure_pbr_mi(
            pbr_master, "MI_P121_TalismanPaper", albedo_tex=cloth_a, normal_tex=cloth_n,
            tint=[0.96, 0.78, 0.28, 1.0], metallic=0.0, roughness=0.80,
            emissive=[0.28, 0.18, 0.04, 1.0],
        ),
        "VFX_METAL": ensure_pbr_mi(
            pbr_master, "MI_P121_VFX_Metal", albedo_tex=brass_a, normal_tex=brass_n,
            tint=[1.0, 0.94, 0.68, 1.0], metallic=0.95, roughness=0.12,
            emissive=[2.8, 2.35, 1.05, 1.0],
        ),
        "VFX_WOOD": ensure_pbr_mi(
            pbr_master, "MI_P121_VFX_Wood", albedo_tex=wood_a, normal_tex=wood_n,
            tint=[0.22, 0.78, 0.38, 1.0], metallic=0.05, roughness=0.55,
            emissive=[0.35, 1.65, 0.62, 1.0],
        ),
        "VFX_WATER": ensure_pbr_mi(
            pbr_master, "MI_P121_VFX_Water", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.36, 0.88, 1.0, 1.0], metallic=0.15, roughness=0.10,
            emissive=[0.55, 1.95, 2.85, 1.0],
        ),
        "VFX_FIRE": ensure_pbr_mi(
            pbr_master, "MI_P121_VFX_Fire", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[1.0, 0.34, 0.08, 1.0], metallic=0.0, roughness=0.25,
            emissive=[3.2, 0.88, 0.14, 1.0],
        ),
        "VFX_EARTH": ensure_pbr_mi(
            pbr_master, "MI_P121_VFX_Earth", albedo_tex=stone_a, normal_tex=stone_n,
            tint=[0.66, 0.50, 0.24, 1.0], metallic=0.12, roughness=0.72,
            rim=[1.2, 0.85, 0.25, 1.0], emissive=[0.42, 0.28, 0.08, 1.0],
        ),
    }
    return mats


def build_3d_meshes(asset_sub, mats: dict) -> list[str]:
    GSP = unreal.GeometryScript_Primitives
    rev_opts = unreal.GeometryScriptRevolveOptions()
    saved: list[str] = []

    def _save(dm, name: str, mlist: list) -> str:
        path = f"{MESH_PKG}/{name}"
        _save_dm(asset_sub, dm, path, mlist)
        saved.append(path)
        return path

    # =========================================================================
    # A. CORE CHARACTER 3D SOCKETED GEAR & DEMON ANATOMY
    # =========================================================================

    # 1. Hero — Taoist Lotus Jade Topknot Crown + Flowing Silk Ribbons (道剑天师·莲花玉冠)
    dm = _new_dm()
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, 11), 10.5, 6.0, 10, 1, True)  # Hair bun base
    GSP.append_cylinder(dm, _opts(1), _xf(0, 0, 16), 7.5, 9.5, 8, 1, True)  # Lotus crown body
    GSP.append_torus(dm, _opts(1), _xf(0, 0, 14), rev_opts, 11.2, 1.8, 12, 8)  # Headband circlet
    GSP.append_cylinder(dm, _opts(2), _xf(0, 0, 21, pitch=90.0), 1.3, 28.0, 8, 1, True)  # Jade hairpin
    # Two trailing white-silk Taoist crown ribbons behind head (-X in upright local space)
    GSP.append_box(dm, _opts(0), _xf(-14, -4.5, -4, pitch=24.0, roll=8.0), 3.0, 4.2, 34.0)
    GSP.append_box(dm, _opts(0), _xf(-16, 4.5, -6, pitch=28.0, roll=-8.0), 3.0, 4.2, 38.0)
    _save(dm, "SM_P121_TaoistCrown", [mats["TAOIST_SILK"], mats["BRONZE"], mats["VFX_WATER"]])

    # 2. Hero — Layered Song-Dynasty Cloud-Shoulder Taoist Robe & Bronze Bagua Chest Mirror
    dm = _new_dm()
    GSP.append_box(dm, _opts(0), _xf(0, 0, -6), 28.0, 38.0, 48.0)  # Inner white robe cuirass
    GSP.append_box(dm, _opts(1), _xf(0, 0, 14), 32.0, 52.0, 12.0)  # Navy cloud-shoulder mantle
    GSP.append_box(dm, _opts(1), _xf(0, -24, 6, roll=22.0), 22.0, 10.0, 22.0)  # Left draped sleeve guard
    GSP.append_box(dm, _opts(1), _xf(0, 24, 6, roll=-22.0), 22.0, 10.0, 22.0)  # Right draped sleeve guard
    GSP.append_cylinder(dm, _opts(2), _xf(14.5, 0, 2, pitch=90.0), 9.5, 2.8, 8, 1, True)  # Chest Bagua mirror
    # Sweeping back cape robe panel
    GSP.append_box(dm, _opts(0), _xf(-16, 0, -34, pitch=14.0), 5.0, 44.0, 74.0)
    _save(dm, "SM_P121_TaoistRobeMantle", [mats["TAOIST_SILK"], mats["TAOIST_NAVY"], mats["BRONZE"]])

    # 3. Hero — Octagonal Engraved Bronze Bagua Shield (青铜八卦盾)
    dm = _new_dm()
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, 0, pitch=90.0), 28.0, 4.5, 8, 1, True)
    GSP.append_torus(dm, _opts(1), _xf(2.5, 0, 0, pitch=90.0), rev_opts, 26.5, 2.6, 8, 8)
    GSP.append_cylinder(dm, _opts(2), _xf(3.2, 0, 0, pitch=90.0), 10.5, 2.5, 16, 1, True)
    _save(dm, "SM_P121_BaguaShield", [mats["TAOIST_NAVY"], mats["BRONZE"], mats["VFX_METAL"]])

    # 4. Elite TreeDemon — Asymmetric Gnarled Deadwood Antler Crown & Jade Demon Eyes (千年树妖·虬枝妖冠)
    dm = _new_dm()
    GSP.append_sphere_lat_long(dm, _opts(0), _xf(0, 0, 6), 13.5, 10, 10)  # Bark skull mask
    GSP.append_sphere_lat_long(dm, _opts(1), _xf(11.8, -4.6, 8), 3.0, 8, 8)  # Glowing left jade eye
    GSP.append_sphere_lat_long(dm, _opts(1), _xf(11.8, 4.6, 8), 3.0, 8, 8)  # Glowing right jade eye
    # Asymmetric spreading deadwood branches growing from crown
    branches = [
        (0, -10, 16, -12, 0, -34, 4.6, 0.9, 54.0),
        (0, 11, 17, 8, 0, 38, 5.2, 1.0, 62.0),
        (-5, -24, 44, -20, 0, -56, 3.0, 0.6, 38.0),
        (-4, 28, 48, 14, 0, 52, 3.2, 0.6, 42.0),
        (-6, 0, 20, -28, 0, 8, 4.2, 0.8, 48.0),
    ]
    for x, y, z, p, yw, r, r0, r1, h in branches:
        GSP.append_cone(dm, _opts(0), _xf(x, y, z, pitch=p, yaw=yw, roll=r), r0, r1, h, 7, 1, True)
    _save(dm, "SM_P121_TreeAntlerCrown", [mats["TREE_BARK"], mats["TREE_MOSS_GLOW"]])

    # 5. Elite TreeDemon — Gnarled Bark Carapace + Sprouting Back Branches (树妖躯壳与背枝)
    dm = _new_dm()
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, -26), 21.0, 56.0, 9, 1, True)
    GSP.append_sphere_lat_long(dm, _opts(1), _xf(16.0, 0, 4), 7.5, 8, 8)  # Glowing jade spirit core in chest
    for dy, ang in [(-22, -48), (22, 48), (-14, -28), (14, 28)]:
        GSP.append_cone(dm, _opts(0), _xf(-14, dy, 16, pitch=-32.0, roll=ang), 6.2, 1.2, 72.0, 7, 1, True)
    _save(dm, "SM_P121_TreeBarkHusk", [mats["TREE_BARK"], mats["TREE_MOSS_GLOW"]])

    # 6. Elite TreeDemon — Coiling Ground-Root Lower Skirt (盘根树妖根座)
    dm = _new_dm()
    GSP.append_cone(dm, _opts(0), _xf(0, 0, -82), 54.0, 20.0, 86.0, 10, 1, True)
    for k in range(7):
        ang = k * (360.0 / 7.0)
        rad = math.radians(ang)
        GSP.append_cone(
            dm, _opts(0 if k % 2 == 0 else 1),
            _xf(math.cos(rad) * 32.0, math.sin(rad) * 32.0, -80.0, pitch=55.0, yaw=ang),
            9.5, 1.8, 56.0, 7, 1, True,
        )
    _save(dm, "SM_P121_TreeRootSkirt", [mats["TREE_BARK"], mats["TREE_MOSS_GLOW"]])

    # 7. Elite TreeDemon — Twisted Living Briar Vine-Staff (千年妖藤法杖)
    dm = _new_dm()
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, -45), 3.6, 155.0, 8, 1, True)
    GSP.append_cone(dm, _opts(0), _xf(0, -5, 108, roll=-24.0), 4.2, 0.8, 38.0, 7, 1, True)
    GSP.append_cone(dm, _opts(0), _xf(0, 6, 112, roll=28.0), 3.8, 0.8, 32.0, 7, 1, True)
    GSP.append_sphere_lat_long(dm, _opts(1), _xf(0, 0, 118), 9.5, 10, 10)  # Glowing willow-wisp orb
    _save(dm, "SM_P121_TreeVineStaff", [mats["TREE_BARK"], mats["TREE_MOSS_GLOW"]])

    # 8. Boss Black Mountain — Hulking Spiked Obsidian Pauldrons & War Cuirass (黑山老妖玄铁重铠)
    dm = _new_dm()
    GSP.append_box(dm, _opts(0), _xf(0, 0, -4), 36.0, 48.0, 52.0)
    GSP.append_sphere_lat_long(dm, _opts(0), _xf(0, -34, 18), 18.0, 10, 10)  # Left massive pauldron
    GSP.append_sphere_lat_long(dm, _opts(0), _xf(0, 34, 18), 18.0, 10, 10)  # Right massive pauldron
    GSP.append_cone(dm, _opts(1), _xf(0, -44, 30, roll=-42.0), 6.0, 0.8, 34.0, 7, 1, True)  # Left pauldron spike
    GSP.append_cone(dm, _opts(1), _xf(0, 44, 30, roll=42.0), 6.0, 0.8, 34.0, 7, 1, True)  # Right pauldron spike
    GSP.append_sphere_lat_long(dm, _opts(2), _xf(19.0, 0, 4), 10.0, 10, 10)  # Demon chest furnace core
    _save(dm, "SM_P121_BossPauldrons", [mats["BOSS_OBSIDIAN"], mats["BRONZE"], mats["BOSS_BLOODMOON"]])

    # 9. Boss Phase 2 ONLY — 4 Towering Soul-Summoning War Banners + Dorsal Molten Spikes + Blood-Moon Ring!
    dm = _new_dm()
    # Blood-Moon flaming halo behind Boss shoulders
    GSP.append_torus(dm, _opts(1), _xf(-24, 0, 48, pitch=90.0), rev_opts, 62.0, 4.5, 20, 8)
    # 4 Towering Soul-Summoning War Banners fanning out from Boss spine (-48, -18, +18, +48 deg)
    for dy, roll_deg in [(-34, -36.0), (-14, -14.0), (14, 14.0), (34, 36.0)]:
        GSP.append_cylinder(dm, _opts(0), _xf(-26, dy, 18, pitch=-16.0, roll=roll_deg), 2.4, 145.0, 8, 1, True)
        # Banner flag cloth
        flag_y = dy + math.sin(math.radians(roll_deg)) * 88.0
        flag_z = 18.0 + math.cos(math.radians(roll_deg)) * 96.0
        GSP.append_box(dm, _opts(2), _xf(-34, flag_y, flag_z, pitch=-12.0, roll=roll_deg), 3.0, 22.0, 62.0)
        GSP.append_cone(dm, _opts(1), _xf(-30, flag_y * 1.15, flag_z + 36.0, roll=roll_deg), 5.0, 0.8, 22.0, 6, 1, True)
    # Jagged molten dorsal spikes along spine
    for sz in (-12, 8, 28):
        GSP.append_cone(dm, _opts(1), _xf(-22, 0, sz, pitch=-58.0), 8.0, 1.0, 42.0, 6, 1, True)
    _save(dm, "SM_P121_BossPhase2SoulBanners", [mats["BOSS_OBSIDIAN"], mats["BOSS_BLOODMOON"], mats["BLOOD_BANNER"]])

    # =========================================================================
    # B. 《深山妖境》 REAL 3D MULTI-LAYER ENVIRONMENT MESHES
    # =========================================================================

    # 10. Midground — Ruined Ancient Chinese Mountain Temple Gate (深山古寺残破石山门)
    dm = _new_dm()
    # Twin carved stone pillars
    for px in (-220.0, 220.0):
        GSP.append_box(dm, _opts(0), _xf(px, 0, 20), 58.0, 58.0, 40.0)  # Stone plinth base
        GSP.append_cylinder(dm, _opts(0), _xf(px, 0, 40), 21.0, 310.0, 10, 1, True)  # Pillar shaft
        GSP.append_box(dm, _opts(0), _xf(px, 0, 352), 54.0, 54.0, 22.0)  # Pillar capital
    # Upper stone lintel + broken curved upturned Chinese eaves
    GSP.append_box(dm, _opts(0), _xf(0, 0, 368), 520.0, 46.0, 34.0)
    GSP.append_box(dm, _opts(1), _xf(0, 0, 402), 590.0, 96.0, 22.0)  # Main roof eave
    GSP.append_box(dm, _opts(1), _xf(-270, 0, 422, pitch=18.0), 115.0, 86.0, 18.0)  # Left upturned wing
    GSP.append_box(dm, _opts(1), _xf(270, 0, 422, pitch=-18.0), 115.0, 86.0, 18.0)  # Right upturned wing
    GSP.append_box(dm, _opts(2), _xf(0, 24, 366), 120.0, 6.0, 46.0)  # Engraved temple plaque
    # Fluttering Taoist paper talismans hanging from lintel
    for tx in (-125.0, -78.0, 84.0, 132.0):
        GSP.append_box(dm, _opts(3), _xf(tx, 22, 322, roll=6.0), 14.0, 2.5, 42.0)
    _save(dm, "SM_P121_RuinedMountainGate", [mats["AGED_STONE"], mats["MOSSY_BLUESTONE"], mats["BRONZE"], mats["TALISMAN_GOLD"]])

    # 11. Midground/Foreground — Gnarled Mountain Pine Tree & Coiled Roots (深山虬曲古松)
    dm = _new_dm()
    GSP.append_cone(dm, _opts(0), _xf(0, 0, 0, roll=8.0), 28.0, 16.0, 210.0, 9, 1, True)  # Leaning trunk
    GSP.append_cone(dm, _opts(0), _xf(24, 0, 185, roll=-24.0), 16.0, 7.0, 165.0, 8, 1, True)  # Upper twisted crown
    # Sweeping pine limbs & tiered Song-dynasty foliage pads
    for bx, by, bz, pitch_b, roll_b, blen in [
        (16, 0, 165, 8.0, -58.0, 145.0),
        (-12, 10, 235, -10.0, 52.0, 130.0),
        (45, -8, 295, 6.0, -48.0, 120.0),
    ]:
        GSP.append_cone(dm, _opts(0), _xf(bx, by, bz, pitch=pitch_b, roll=roll_b), 9.0, 2.0, blen, 7, 1, True)
    for fx, fy, fz, frx, fry, frz in [
        (110, 0, 220, 95, 72, 22),
        (-75, 18, 285, 85, 64, 20),
        (95, -12, 345, 98, 70, 24),
        (18, 0, 365, 80, 62, 20),
    ]:
        GSP.append_box(dm, _opts(1), _xf(fx, fy, fz), frx, fry, frz)
    # Coiled roots gripping the earth
    for k in range(5):
        ang = k * 72.0
        rad = math.radians(ang)
        GSP.append_cone(dm, _opts(0), _xf(math.cos(rad) * 26.0, math.sin(rad) * 26.0, 12.0, pitch=66.0, yaw=ang), 11.0, 2.2, 68.0, 7, 1, True)
    _save(dm, "SM_P121_GnarledPineTree", [mats["TREE_BARK"], mats["MOSSY_BLUESTONE"]])

    # 12. Midground — Weathered Temple Stone Steps & Broken Wall (青石台阶与残垣)
    dm = _new_dm()
    for step_i in range(4):
        GSP.append_box(dm, _opts(0), _xf(0, -step_i * 42.0, step_i * 18.0 + 9.0), 460.0 - step_i * 16.0, 48.0, 18.0)
    # Flanking low broken courtyard balustrade walls
    GSP.append_box(dm, _opts(1), _xf(-285, -55, 42), 140.0, 34.0, 84.0)
    GSP.append_box(dm, _opts(1), _xf(285, -55, 36), 140.0, 34.0, 72.0)
    _save(dm, "SM_P121_StoneSteps", [mats["MOSSY_BLUESTONE"], mats["AGED_STONE"]])

    # 13. Nearground — Mossy Carved Chinese Stone Lantern (青苔石灯笼)
    dm = _new_dm()
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, 0), 26.0, 16.0, 6, 1, True)
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, 16), 11.0, 108.0, 6, 1, True)
    GSP.append_cylinder(dm, _opts(0), _xf(0, 0, 124), 24.0, 12.0, 6, 1, True)
    GSP.append_cylinder(dm, _opts(1), _xf(0, 0, 136), 15.0, 34.0, 6, 1, True)  # Warm glowing paper core
    GSP.append_cone(dm, _opts(0), _xf(0, 0, 170), 36.0, 6.0, 28.0, 6, 1, True)  # Pagoda cap
    GSP.append_sphere_lat_long(dm, _opts(0), _xf(0, 0, 202), 7.5, 8, 8)
    _save(dm, "SM_P121_MossyStoneLantern", [mats["AGED_STONE"], mats["LANTERN_AMBER"]])

    # 14. Farground — Layered 3D Mountain Cliff Ridge (远景层叠山脊)
    dm = _new_dm()
    peaks = [(-480, 0, 0, 220, 24, 340), (-190, -40, 0, 260, 28, 430), (140, -25, 0, 240, 26, 390), (460, 10, 0, 230, 24, 350)]
    for px, py, pz, r0, r1, ph in peaks:
        GSP.append_cone(dm, _opts(0), _xf(px, py, pz), r0, r1, ph, 7, 1, True)
    _save(dm, "SM_P121_MountainRidge", [mats["DARK_RIDGE"]])

    # =========================================================================
    # C. FIVE-ELEMENT 3D SKILL GEOMETRY MESHES
    # =========================================================================

    # 15. METAL — Golden Crescent Sword-Qi Blade Arc (金系月牙剑气)
    dm = _new_dm()
    for seg in range(7):
        ang = -54.0 + seg * 18.0
        rad = math.radians(ang)
        GSP.append_box(dm, _opts(0), _xf(math.cos(rad) * 58.0, 0.0, math.sin(rad) * 85.0, pitch=ang), 24.0, 5.5, 34.0)
    _save(dm, "SM_P121_VFX_MetalSwordArc", [mats["VFX_METAL"]])

    # 16. WOOD — Coiling Emerging Thorn Vine Cluster (木系破土荆棘巨藤)
    dm = _new_dm()
    for k in range(6):
        ang = k * 60.0
        rad = math.radians(ang)
        GSP.append_cone(
            dm, _opts(0 if k % 2 == 0 else 1),
            _xf(math.cos(rad) * 48.0, math.sin(rad) * 48.0, 0.0, pitch=-18.0, yaw=ang, roll=22.0),
            9.0, 1.5, 165.0, 7, 1, True,
        )
    _save(dm, "SM_P121_VFX_WoodVineCluster", [mats["VFX_WOOD"], mats["TREE_BARK"]])

    # 17. WATER — Crystalline Frost Shards & Wave Ring (水系寒潮冰晶簇)
    dm = _new_dm()
    GSP.append_torus(dm, _opts(0), _xf(0, 0, 12), rev_opts, 68.0, 6.0, 16, 8)
    for k in range(8):
        ang = k * 45.0
        rad = math.radians(ang)
        GSP.append_cone(
            dm, _opts(0),
            _xf(math.cos(rad) * 52.0, math.sin(rad) * 52.0, 6.0, pitch=18.0, yaw=ang),
            12.0, 0.8, 92.0 + (k % 2) * 32.0, 6, 1, True,
        )
    _save(dm, "SM_P121_VFX_WaterFrostCrystals", [mats["VFX_WATER"]])

    # 18. FIRE — Cinnabar Talisman Flame Spiral Plume (火系朱砂符火柱)
    dm = _new_dm()
    GSP.append_cone(dm, _opts(0), _xf(0, 0, 0), 48.0, 8.0, 180.0, 10, 1, True)
    for k in range(5):
        ang = k * 72.0
        rad = math.radians(ang)
        GSP.append_box(dm, _opts(1), _xf(math.cos(rad) * 56.0, math.sin(rad) * 56.0, 48.0 + k * 24.0, yaw=ang + 90.0), 18.0, 3.0, 36.0)
    _save(dm, "SM_P121_VFX_FireTalismanPlume", [mats["VFX_FIRE"], mats["TALISMAN_GOLD"]])

    # 19. EARTH — Erupting Jagged Obsidian Rock Spikes (土地裂岩刺阵列)
    dm = _new_dm()
    for sx, sy, sr, sh, sp in [
        (0, 0, 26.0, 145.0, 6.0),
        (-38, 22, 19.0, 105.0, -18.0),
        (42, -18, 21.0, 118.0, 22.0),
        (-24, -36, 16.0, 88.0, 14.0),
        (28, 34, 17.0, 94.0, -14.0),
    ]:
        GSP.append_cone(dm, _opts(0), _xf(sx, sy, 0.0, pitch=sp), sr, 2.0, sh, 6, 1, True)
    _save(dm, "SM_P121_VFX_EarthRockSpikes", [mats["VFX_EARTH"]])

    return saved


def main() -> None:
    _, asset_sub, _ = _subsystems()
    audio_assets = import_phase12_1_audio(asset_sub)
    mats = build_materials(asset_sub)
    meshes = build_3d_meshes(asset_sub, mats)
    report = {
        "status": "OK",
        "audio_imported_count": len(audio_assets),
        "audio_assets": audio_assets,
        "materials_created_count": len(mats),
        "meshes_created_count": len(meshes),
        "meshes": meshes,
    }
    OUT_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    OUT_MANIFEST.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    unreal.log("[PHASE12_1_BUILD] " + json.dumps({"audio": len(audio_assets), "mats": len(mats), "meshes": len(meshes)}))


if __name__ == "__main__":
    main()
