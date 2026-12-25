"""UE 5.9 Headless Importer for Phase 9 《五行铸剑》 3rd Backdrop & 6 Dynamic Audio Tracks."""

from __future__ import annotations

import json
from pathlib import Path

import unreal

REPO_ROOT = Path(r"D:\Workspace\AegisForge")
RAW_ART = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopArt"
RAW_AUDIO = REPO_ROOT / "ue5_rift_echoes" / "RawAssets" / "TabletopAudio"


def _import_asset(src_file: Path, dest_path: str, asset_name: str) -> str:
    task = unreal.AssetImportTask()
    task.filename = str(src_file)
    task.destination_path = dest_path
    task.destination_name = asset_name
    task.replace_existing = True
    task.automated = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    obj_path = f"{dest_path}/{asset_name}"
    if unreal.EditorAssetLibrary.does_asset_exist(obj_path):
        unreal.EditorAssetLibrary.save_asset(obj_path, only_if_is_dirty=False)
    return obj_path


def main() -> None:
    t_bg = _import_asset(RAW_ART / "T_BG_DeepMountainMist.png", "/Game/RiftTable/Textures", "T_BG_DeepMountainMist")
    mi_path = "/Game/RiftTable/Materials/MI_BG_DeepMountainMist"
    tex = unreal.load_asset(t_bg)
    if not unreal.EditorAssetLibrary.does_asset_exist(mi_path):
        unreal.EditorAssetLibrary.duplicate_asset("/Game/RiftTable/Materials/MI_BG_BlackMountainShrine", mi_path)
    mi = unreal.load_asset(mi_path)
    if mi is not None and tex is not None:
        try:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mi, "BaseTex", tex)
        except Exception:
            pass
        unreal.EditorAssetLibrary.save_asset(mi_path, only_if_is_dirty=False)

    imported_audio = []
    for wav in sorted(RAW_AUDIO.glob("*.wav")):
        imported_audio.append(_import_asset(wav, "/Game/RiftTable/Audio", wav.stem))

    unreal.log("[PHASE9_IMPORT] " + json.dumps({"bg_mi": mi_path, "audio_imported": len(imported_audio)}, ensure_ascii=False))


main()
