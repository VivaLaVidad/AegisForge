"""GUI PIE evidence observer. Commands request captures only and never alter gameplay."""
import json
import os
import math
import shutil
import struct
import time
import traceback
from pathlib import Path
import unreal
from aegis_tools import rift_table_game

if os.environ.get("AEGISFORGE_PIE_AUDIT") != "1":
    raise RuntimeError("PIE audit requires an explicitly enabled audit session")

ROOT = Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())).resolve()
OUT = ROOT.parent / "artifacts/phase_d2"
SHOTS = OUT / "screenshots"
UE_SHOTS = ROOT / "Saved/Screenshots/WindowsEditor"
COMMAND = OUT / "pie_audit_command.json"
SHOTS.mkdir(parents=True, exist_ok=True)
state = {"requested": False, "shot": None, "frames": [], "last": None, "phase": "", "bounds": "", "auto": set(), "started": 0}
original_tick = rift_table_game.RiftTableRuntime.tick

def log(message):
    unreal.log("[D2_AUDIT] " + message)
    with (OUT / "pie_audit_events.log").open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + message + "\n")

def observed_tick(self, dt):
    now = time.perf_counter()
    if self.phase in {"PLAYER_TURN", "ENEMY_TURN", "END_RESOLVE"}:
        if state["last"] is not None:
            state["frames"].append(now-state["last"])
        state["last"] = now
    else:
        state["last"] = None
    return original_tick(self, dt)

rift_table_game.RiftTableRuntime.tick = observed_tick

def shot(sess, name):
    if state["shot"]:
        return False
    state["shot"] = (name, time.time(), set(p.name for p in UE_SHOTS.glob("*.png")))
    unreal.SystemLibrary.execute_console_command(sess.world, "Shot", sess.pc)
    log("Screenshot requested " + name + " phase=" + str(sess.phase))
    return True

def project_bounds(sess):
    pc = sess.pc
    width, height = pc.get_viewport_size()
    if width <= 0 or height <= 0:
        return
    stage = getattr(sess, "p13_stage", None)
    if not stage:
        return
    actors = [("hero", stage.hero_actor, (.12,.34,.24,.76))]
    for i, enm in enumerate(sess.enemies):
        if enm["hp"] > 0:
            actors.append(("enemy_"+str(i), stage.acts.get("P13_ENEMY_"+str(i)), (.50,.88,.22,.76)))
    result = []
    for label, actor, limits in actors:
        if actor is None:
            result.append({"actor": label, "pass": False, "error": "missing actor"})
            continue
        origin, extent = actor.get_actor_bounds(False)
        pts = []
        for x in (-1,1):
            for y in (-1,1):
                for z in (-1,1):
                    v = unreal.Vector(origin.x+x*extent.x, origin.y+y*extent.y, origin.z+z*extent.z)
                    point = pc.project_world_location_to_screen(v, False)
                    if point is not None:
                        pts.append((point.x/width,point.y/height))
        if len(pts) != 8:
            result.append({"actor": label, "pass": False, "error": "projection failed"})
            continue
        x0,x1=min(p[0] for p in pts),max(p[0] for p in pts)
        y0,y1=min(p[1] for p in pts),max(p[1] for p in pts)
        a,b,c,d=limits
        result.append({"actor":label,"x":[round(x0,4),round(x1,4)],"y":[round(y0,4),round(y1,4)],
                       "pass":a<=x0 and x1<=b and c<=y0 and y1<=d})
    data={"viewport":[width,height],"actors":result}
    signature=json.dumps(data,ensure_ascii=False)
    if signature != state["bounds"]:
        state["bounds"]=signature
        log("D2_PROJECTION " + signature)
        (OUT/"pie_projection_bounds.json").write_text(json.dumps(data,indent=2),encoding="utf-8")

def tick(delta):
    try:
        les=unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
        if not state["requested"]:
            if not les.is_in_play_in_editor():
                return
            state["requested"]=True
            state["started"]=time.time()
            log("GUI PIE observed")
        sess=rift_table_game._ACTIVE_SESSION
        if not sess:
            return
        if sess.phase != state["phase"]:
            state["phase"]=sess.phase
            state["phase_since"]=time.time()
            log("PHASE "+str(sess.phase))
            if sess.phase in {"PLAYER_TURN","ENEMY_TURN"}:
                project_bounds(sess)
        if state["shot"] and UE_SHOTS.is_dir():
            name,ts,seen=state["shot"]
            for p in sorted(UE_SHOTS.glob("*.png"),key=lambda p:p.stat().st_mtime):
                if p.name not in seen and p.stat().st_mtime>=ts-.2 and p.stat().st_size>4096:
                    with p.open("rb") as png:
                        header=png.read(24)
                    if header[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">II",header[16:24]) != (1280,720):
                        state["shot"]=None
                        log("Rejected non-PIE screenshot "+name)
                        break
                    shutil.copy2(p,SHOTS/(name+".png"))
                    state["shot"]=None
                    state["auto"].add(name)
                    log("Captured "+name)
                    break
        if COMMAND.exists() and not state["shot"]:
            cmd=json.loads(COMMAND.read_text(encoding="utf-8-sig"))
            COMMAND.unlink()
            if cmd.get("action")=="shot":
                name=cmd["name"]
                if name not in {"01_class_select_clean","02_tutorial_step1_spotlight","03_combat_synergy_hover","04_water_vfx_and_lunge_peak","05_settlement_clean","06_victory_settlement_clean"}:
                    raise ValueError("unknown capture name")
                shot(sess,name)
            elif cmd.get("action")=="autoplay":
                import runpy
                state["play_step"] = runpy.run_path(str(Path(__file__).with_name("phase_d2_polish_autoplay.py")))["step"]
                state["play_next"] = time.monotonic() + 1
                log("AUDIT_AUTOPLAY enabled via normal game actions")
            elif cmd.get("action")=="boss":
                if sess.phase != "PLAYER_TURN" or not sess.act_map:
                    raise RuntimeError("Boss audit requires an active run")
                boss = next(n for row in sess.act_map for n in row if n["type"] == "BOSS")
                sess._d2_finish_guide()
                sess.enter_act_node(boss["id"])
                state["boss_auto"] = True
                state["boss_next"] = time.monotonic() + 1.0
                log("AUDIT_BOSS entered via act node")
            elif cmd.get("action")=="end":
                les.editor_request_end_play()
                log("PIE end requested without saving")
        if state.get("play_step") and time.monotonic() >= state.get("play_next", 0):
            if sess.phase in {"VICTORY", "DEFEAT"}:
                state["play_step"] = None
                log("AUDIT_AUTOPLAY terminal " + sess.phase)
            else:
                state["play_step"](sess)
                state["play_next"] = time.monotonic() + .65
        if state.get("boss_auto") and sess.phase == "PLAYER_TURN" and time.monotonic() >= state.get("boss_next", 0):
            if sess.flying_card is None and sess.hero_dash is None:
                living = [e for e in sess.enemies if e["hp"] > 0]
                choices = []
                for i, cid in enumerate(sess.hand):
                    card = sess.catalog[cid]
                    if int(card.get("cost", 0)) <= sess.energy:
                        for enemy in living:
                            pv = sess.preview_card_on_enemy(card, enemy, hand_idx=i)
                            choices.append((pv["est_dmg"], -int(card.get("cost", 0)), i, enemy))
                if choices and living:
                    _, _, i, enemy = max(choices, key=lambda v: (v[0], v[1]))
                    log("AUDIT_BOSS play " + sess.hand[i] + " -> " + enemy["name"])
                    sess._play_card(i, enemy)
                elif living:
                    log("AUDIT_BOSS end player turn")
                    sess.end_player_turn()
                state["boss_next"] = time.monotonic() + 1.25
        if sess.phase in {"VICTORY", "DEFEAT"}:
            state["boss_auto"] = False
        if sess.phase == "PLAYER_TURN" and getattr(sess, "d2_guide_step", 3) == 0:
            state.setdefault("guide_since", time.time())
        if not state["shot"]:
            if sess.phase=="CLASS_SELECT" and time.time()-state.get("phase_since",time.time()) > 2.0 and "01_class_select_clean" not in state["auto"]:
                shot(sess,"01_class_select_clean")
            elif sess.phase=="PLAYER_TURN" and getattr(sess,"d2_guide_step",3)==0 and time.time()-state.get("guide_since", time.time()) > 2.0 and "02_tutorial_step1_spotlight" not in state["auto"]:
                shot(sess,"02_tutorial_step1_spotlight")
            elif sess.phase=="PLAYER_TURN" and getattr(sess, "d2_guide_step", 3) >= 3 and (getattr(sess,"selected_hand_idx",None) is not None or getattr(sess,"hovered_card_idx",None) is not None) and "03_combat_synergy_hover" not in state["auto"]:
                shot(sess,"03_combat_synergy_hover")
            elif getattr(sess, "d2_guide_step", 3) >= 3 and any(el=="WATER" and .12<=sess.elapsed_time-t<=.32 for _,el,t in getattr(sess,"_d2_fx",[])) and "04_water_vfx_and_lunge_peak" not in state["auto"]:
                shot(sess,"04_water_vfx_and_lunge_peak")
            elif sess.phase == "VICTORY" and time.time()-state.get("phase_since",time.time()) > 1.0 and "06_victory_settlement_clean" not in state["auto"]:
                shot(sess,"06_victory_settlement_clean")
            elif sess.phase == "DEFEAT" and "05_settlement_clean" not in state["auto"]:
                shot(sess,"05_settlement_clean")
        if len(state["frames"]) and len(state["frames"]) % 120 == 0:
            write_metrics()
    except Exception:
        log("RECORDER_ERROR "+traceback.format_exc())
        if not state["requested"]:
            unreal.unregister_slate_post_tick_callback(handle)

def write_metrics():
    frames=sorted(state["frames"])
    if not frames:
        return
    data={"source":"GUI PIE runtime tick wall clock","frames":len(frames),
          "duration_sec":sum(frames),"avg_fps":len(frames)/sum(frames),
          "p50_frame_ms":frames[(len(frames)-1)//2]*1000,
          "p95_frame_ms":frames[math.ceil(len(frames)*.95)-1]*1000}
    (OUT/"pie_tick_metrics.json").write_text(json.dumps(data,indent=2),encoding="utf-8")

try:
    play=unreal.load_object(None,"/Script/UnrealEd.Default__LevelEditorPlaySettings")
    play.set_editor_property("new_window_width",1280)
    play.set_editor_property("new_window_height",717)
    log("PIE window size configured for 1280x720 viewport")
except Exception as exc:
    log("PIE window size configuration failed "+str(exc))
handle=unreal.register_slate_post_tick_callback(tick)
