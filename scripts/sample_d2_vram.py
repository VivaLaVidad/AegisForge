"""Sample GPU memory during the GUI PIE audit."""
import csv, json, statistics, subprocess, time
from datetime import datetime, timezone
from pathlib import Path
out=Path(__file__).resolve().parents[1]/"artifacts/phase_d2"
stop=out/"stop_vram_sampling"
rows=[]
with (out/"pie_vram_samples.csv").open("w",newline="",encoding="utf-8") as f:
    writer=csv.writer(f)
    writer.writerow(["timestamp_utc","memory_used_mb","gpu_util_pct"])
    while not stop.exists():
        try:
            result=subprocess.run(["nvidia-smi","--query-gpu=memory.used,utilization.gpu","--format=csv,noheader,nounits"],capture_output=True,text=True,check=True,timeout=5)
            mem,util=[int(x.strip()) for x in result.stdout.splitlines()[0].split(",")]
            rows.append((mem,util))
            writer.writerow([datetime.now(timezone.utc).isoformat(),mem,util]); f.flush()
        except Exception as exc:
            writer.writerow([datetime.now(timezone.utc).isoformat(),"ERROR",type(exc).__name__]); f.flush()
        time.sleep(1)
if rows:
    data={"source":"nvidia-smi 1s sampling","sample_count":len(rows),"baseline_vram_mb":rows[0][0],
          "peak_vram_mb":max(r[0] for r in rows),"avg_vram_mb":round(statistics.mean(r[0] for r in rows),2)}
    (out/"pie_vram_metrics.json").write_text(json.dumps(data,indent=2),encoding="utf-8")
