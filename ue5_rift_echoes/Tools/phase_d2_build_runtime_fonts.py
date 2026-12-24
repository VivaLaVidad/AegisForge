"""Create runtime fonts from the imported FontFace assets when UE exposes the composite."""
import json
import re
from pathlib import Path
import unreal

report = {}
source_path = "/Game/RiftTable/Fonts/F_RiftChinese"
for face_name, name in (("F_SongD2", "U_SongD2"), ("F_KaiD2", "U_KaiD2")):
    try:
        source = unreal.load_asset(source_path)
        composite = source.get_editor_property("composite_font")
        text = composite.export_text()
        pattern = r'FontFaceAsset="[^"]+"'
        face_path = f"/Game/Fonts/{face_name}.{face_name}"
        replaced, count = re.subn(pattern, lambda _: "FontFaceAsset=" + chr(34) + "/Script/Engine.FontFace" + chr(39) + face_path + chr(39) + chr(34), text)
        if not count:
            raise RuntimeError("Composite font has no replaceable asset references: " + text[:300])
        composite.import_text(replaced)
        if face_path not in composite.export_text():
            raise RuntimeError("Composite did not accept font face")
        path = "/Game/Fonts/" + name
        font = unreal.load_asset(path) or unreal.EditorAssetLibrary.duplicate_asset(source_path, path)
        font.set_editor_property("composite_font", composite)
        unreal.EditorAssetLibrary.save_loaded_asset(font, only_if_is_dirty=False)
        report[name] = "saved"
    except Exception as exc:
        report[name] = str(exc)
Path(r"D:/Workspace/AegisForge/artifacts/phase_d2/runtime_fonts.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
