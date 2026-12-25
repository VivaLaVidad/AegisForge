from pathlib import Path
import sys
from unittest.mock import patch
from scripts import evolve_expert_heuristic as evolution
ue=Path(__file__).resolve().parents[1]/"ue5_rift_echoes/Plugins/AegisForgeTools/Content/Python"
sys.path.insert(0,str(ue))
from aegis_tools.rift_game.juice_audio import FlowMusicController

def test_d2_music_requires_stable_state():
    music=FlowMusicController()
    assert music.request_state("EXPLORE",0.4)==""
    assert music.request_state("COMBAT",0.4)==""
    assert music.request_state("EXPLORE",0.4)==""
    assert music.request_state("EXPLORE",0.4)=="EXPLORE"
    assert music.request_state("BOSS",0.7)=="EXPLORE"
    assert music.request_state("BOSS",0.11)=="BOSS"

def test_d2_context_example_and_restricted_methods():
    sample=evolution.SYSTEM_CONTEXT.split("合法示例\n",1)[1]
    assert evolution.validate_ast_safety(sample)[0]
    assert evolution.evaluate_heuristic(sample)["safe"]
    assert not evolution.validate_ast_safety("def score_card_play(state, card, history): return history.count('x')")[0]

def test_d2_reflexion_records_rejection(tmp_path):
    bad="def score_card_play(state, card, history): return history.count('x')"
    good=evolution.BASELINE_SOURCE
    with patch.object(evolution,"_propose_candidate_llm",side_effect=[bad,good]):
        result=evolution.run_evolution("openai_compatible",1,1,output_dir=tmp_path)
    item=result["history"][1]
    assert item["reflexion_recovered"]
    assert "FORBIDDEN_ATTR" in item["raw_rejected"]["error"]
    assert result["valid_candidates"]==1
