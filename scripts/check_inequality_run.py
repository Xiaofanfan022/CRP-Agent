"""Two-process, network-free endurance check with real LP, graph tools and SQLite.

From repository root: python scripts/check_inequality_run.py
The mock replaces the HTTP completion only. No live API settings are read.
"""
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/".venv"/"crp-v2"), str(ROOT)]
os.environ["LANGSMITH_TRACING"] = os.environ["LANGCHAIN_TRACING_V2"] = "false"


def worker(directory, limit):
    from crp_agent.agent_v2.runner import run
    from crp_agent.config import INVARIANTS
    cfg = dict(mode="run", tasks=["inequalities"], limit=100, calls=limit,
               tokens=2500000, model="offline-fixture",output=600,guided=True)
    requests = []

    def fixture(*args, **kwargs):
        obs = json.loads(kwargs["json"]["messages"][1]["content"])
        step = obs["round"]
        if obs["memory"]["outcomes"].get("pending",0) != sum(
                1 for line in (directory/"trace.jsonl").read_text(encoding="utf8").splitlines()
                if json.loads(line)["status"]=="pending"):
            raise AssertionError("pending count mismatch")
        assert "holdout" not in json.dumps(obs)
        requests.append(step)
        rng = random.Random(144+step)
        t, *ps = rng.sample(INVARIANTS,4)
        d = dict(target=t, predictors=ps, signs=[rng.choice([-1,1]) for p in ps],
                 strategy=rng.choice(["dense","sparse","random","color"]),
                 direction=rng.choice(["le","ge"]))
        if step==1:
            d.update(target="chi", predictors=["n","alpha","omega"], signs=[1,-1,1],
                     direction="le",strategy="color")
        action = dict(action="propose",args=d,reason="fixture",expected="test",feedback="test")
        r = Mock(status_code=200)
        r.json.return_value = {"choices":[{"message":{"content":json.dumps(action)}}],
                               "usage":{"total_tokens":100}}
        return r

    env = dict(OPENAI_API_KEY="stub",OPENAI_BASE_URL="https://fake.invalid",MODEL_NAME=cfg["model"])
    with patch("crp_agent.agent_v2.planner.settings",return_value=env), \
         patch("crp_agent.agent_v2.planner.requests.post",side_effect=fixture):
        code = run(directory,cfg,1)
    assert len(requests)==len(set(requests))
    if limit==40:
        assert len(requests)==40
    assert code == (2 if limit==40 else 0)
    assert bool(json.loads((directory/"candidates.json").read_text(encoding="utf8"))) == (limit==100)


def main():
    from crp_agent.agent_v2.inequalities import verify
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        for limit in (40,100):
            subprocess.run([sys.executable, str(Path(__file__).resolve()), folder, str(limit)],check=True)
        events = [json.loads(row) for row in (path/"trace.jsonl").read_text(encoding="utf8").splitlines()]
        assert len(events)==100
        calls = 0
        for i,e in enumerate(events,1):
            calls += e["decision"].get("origin")!="rule"
            assert i==e["step"] and calls==e["calls_so_far"], e["step"]
        assert all(e["status"]!="pending" for e in events)
        verify(events)
        metrics = json.loads((path/"analysis.json").read_text(encoding="utf8"))
        print(json.dumps({"mode":"mock-http","pause_after_requests":40,"rounds":len(events),
                          "rule_steps":100-calls,"mock_calls":calls,
                          "outcomes":metrics["outcomes"],"replayed":True}))


if __name__ == "__main__":
    if len(sys.argv)==3:
        worker(Path(sys.argv[1]),int(sys.argv[2]))
    else:
        main()
