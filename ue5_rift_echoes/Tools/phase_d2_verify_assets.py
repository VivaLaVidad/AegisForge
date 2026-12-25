"""Verify imported D2 asset types and font references inside UE."""
import json
from pathlib import Path
import unreal

report = {}
paths = ["/Game/Fonts/U_SongD2", "/Game/Fonts/U_KaiD2"]
paths += ["/Game/Audio/BGM/" + x for x in
          ("bgm_map_explore", "bgm_combat_wuxing", "bgm_boss_heishan")]
paths += ["/Game/VFX/InkTextures/T_Ink_" + x for x in
          ("brush", "wave", "crescent", "bagua", "flame", "crack", "halo", "ripple")]
for path in paths:
    asset = unreal.load_asset(path)
    item = {"class": asset.get_class().get_name() if asset else None}
    if asset and isinstance(asset, unreal.Font):
        item["composite"] = asset.get_editor_property("composite_font").export_text()
    report[path] = item
Path(r"D:/Workspace/AegisForge/artifacts/phase_d2/asset_verification.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
