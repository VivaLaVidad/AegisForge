"""UE 5.9 Headless Importer for Phase 10 Five-Element SFX & Deep Mountain Ambient Audio."""

from __future__ import annotations

import json
from pathlib import Path

import unreal

RAW_AUDIO = Path(r"D:\Workspace\AegisForge\ue5_rift_echoes\RawAssets\TabletopAudio")
TARGET_WAVS = [
    "AMB_DeepMountainWind.wav",
    "SFX_Elem_Metal.wav",
    "SFX_Elem_Wood.wav",
    "SFX_Elem_Water.wav",
    "SFX_Elem_Fire.wav",
    "SFX_Elem_Earth.wav",
]


def main() -> None:
    imported = []
    for fname in TARGET_WAVS:
        src = RAW_AUDIO / fname
        if not src.is_file():
            continue
        task = unreal.AssetImportTask()
        task.filename = str(src)
        task.destination_path = "/Game/RiftTable/Audio"
        task.destination_name = src.stem
        task.replace_existing = True
        task.automated = True
        task.save = True
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        obj = f"/Game/RiftTable/Audio/{src.stem}"
        if unreal.EditorAssetLibrary.does_asset_exist(obj):
            unreal.EditorAssetLibrary.save_asset(obj, only_if_is_dirty=False)
            imported.append(obj)
    unreal.log("[PHASE10_AUDIO_IMPORT] " + json.dumps({"imported": len(imported), "assets": imported}, ensure_ascii=False))


main()
