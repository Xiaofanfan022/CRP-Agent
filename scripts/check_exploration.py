"""Offline adversarial test. Recycle old decisions to force repeated proposals."""
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/".venv"/"crp-v2"),str(ROOT)]
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"
STEPS = 150


def worker(path, cap, source):
    from crp_agent.agent_v2.runner import run
    text = (gzip.decompress(source.read_bytes()).decode("utf8") if source.suffix == ".gz"
            else source.read_text(encoding="utf8"))
    rows = ([json.loads(r) for r in text.splitlines()] if source.suffix==".jsonl"
            else json.loads(text)["events"])
    decisions = [e["decision"] for e in rows if e["decision"].get("origin")!="rule"]
    decisions = decisions[:10]  # Cycle a short sequence to exercise duplicate handling.
    offset = 0 if cap==25 else 25
    def fixture(*args,**kwargs):
        nonlocal offset
        observation = json.loads(kwargs["json"]["messages"][1]["content"])
        assert "holdout" not in json.dumps(observation)
        action = decisions[offset%len(decisions)]
        offset += 1
        result = Mock(status_code=200)
        result.json.return_value = {"choices":[{"message":{"content":json.dumps(action)}}],
                                    "usage":{"total_tokens":100}}
        return result
    cfg=dict(mode="run", model="offline", output=600, tasks=["inequalities"],
             limit=STEPS, calls=cap,tokens=5000000,explore=True,guided=True)
    env=dict(OPENAI_API_KEY="stub",OPENAI_BASE_URL="https://fake.invalid",MODEL_NAME="offline")
    with patch("crp_agent.agent_v2.planner.settings",return_value=env), \
         patch("crp_agent.agent_v2.planner.requests.post",side_effect=fixture):
        code=run(path,cfg,1)
    if cap==25:
        assert code==2 and offset==25
        assert not json.loads((path/"candidates.json").read_text(encoding="utf8"))
    else:
        assert code==0


if __name__=="__main__":
    if len(sys.argv)==4:
        worker(Path(sys.argv[1]),int(sys.argv[2]),Path(sys.argv[3]))
    else:
        from crp_agent.agent_v2.inequalities import verify, form_for
        source = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/"report/evidence/linear1906.json.gz"
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)
            for cap in (25, STEPS):
                subprocess.run([sys.executable,str(Path(__file__).resolve()),directory,str(cap),str(source)],check=True)
            items=[json.loads(r) for r in (path/"trace.jsonl").read_text(encoding="utf8").splitlines()]
            assert len(items)==STEPS
            tried=set()
            by_source = Counter()
            calls=automatic=checked=0
            for i,event in enumerate(items,1):
                d,o=event["decision"],event["outcome"]
                calls += d.get("origin")!="rule"
                automatic += d.get("origin")=="rule"
                checked += event["status"] in ("survived","holdout_failed","refuted")
                assert event["step"]==i and event["calls_so_far"]==calls
                forms=[row["form"] for row in o.get("screened",[])]
                if o["kind"] not in ("duplicate","invalid") and len(forms)<o.get("batch_size",1):
                    forms.append(form_for(d).key)
                origin = d.get("origin","model")
                by_source[origin+"_fits"] += len(forms)
                if event["status"] in ("survived","holdout_failed","refuted"):
                    by_source[origin+"_tested"] += 1
                if event["status"]=="survived":
                    by_source[origin+"_survived"] += 1
                for key in forms:
                    assert key not in tried,key
                    tried.add(key)
            assert automatic and checked and not any(e["status"]=="pending" for e in items)
            verify(items,explore=True)
            print(dict(steps=STEPS,local_batches=automatic,requests=calls,unique_forms=len(tried),
                       tested=checked,by_source=dict(by_source),
                       target_directions=len({tuple(k.split()[:2]) for k in tried}),
                       statuses=dict(Counter(e["status"] for e in items)),
                       checkpoint_MB=round((path/"state.sqlite").stat().st_size/1e6,1)))
