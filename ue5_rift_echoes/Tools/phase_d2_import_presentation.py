"""Run in the UE 5.9 editor Python environment to import D2 assets."""
from pathlib import Path
import json
import subprocess
import tempfile
import unreal

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "phase_d2"
errors = []
imported = []


def import_one(src, folder, name):
    path = folder + "/" + name
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        imported.append(path)
        return unreal.load_asset(path)
    task = unreal.AssetImportTask()
    task.filename = str(src)
    task.destination_path = folder
    task.destination_name = name
    task.automated = True
    task.replace_existing = False
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    asset = unreal.load_asset(path)
    if asset is None:
        raise RuntimeError("Import failed: " + path)
    imported.append(path)
    return asset


for src in sorted((ROOT / "assets/generated/phase_d2_ink").glob("*.png")):
    try:
        import_one(src, "/Game/VFX/InkTextures", src.stem)
    except Exception as exc:
        errors.append(str(exc))

for src in sorted((ROOT / "assets/generated/phase_d2_audio").glob("*.wav")):
    try:
        sound = import_one(src, "/Game/Audio/BGM", src.stem)
        sound.set_editor_property("looping", True)
        unreal.EditorAssetLibrary.save_loaded_asset(sound, only_if_is_dirty=False)
    except Exception as exc:
        errors.append(str(exc))

for name, candidates in (
    ("F_SongD2", ("STSONG.TTF", "simsun.ttc")),
    ("F_KaiD2", ("simkai.ttf", "STXINGKA.TTF")),
):
    try:
        src = next((Path("C:/Windows/Fonts") / f for f in candidates
                    if (Path("C:/Windows/Fonts") / f).is_file()), None)
        if src is None:
            raise FileNotFoundError(name)
        font = import_one(src, "/Game/Fonts", name)
        if not isinstance(font, unreal.FontFace):
            raise TypeError(f"{name}: imported asset is not a FontFace")
    except Exception as exc:
        errors.append(str(exc))

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "asset_import.json").write_text(json.dumps({"imported": imported, "errors": errors},
                                                 ensure_ascii=False, indent=2), encoding="utf-8")
for error in errors:
    unreal.log_error("[REAL_RUNTIME_ERROR] " + error)
unreal.log("[PHASE_D2_IMPORT] " + str(imported))
