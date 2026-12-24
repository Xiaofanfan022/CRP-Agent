"""Recompute the published inequality runs from saved model decisions."""
import argparse
import csv
import math
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / ".venv" / "crp-v2"), str(ROOT)]
from crp_agent.agent_v2.inequalities import verify, datasets, values, correlations
from crp_agent.agent_v2.audit import analyze
from crp_agent.agent_v2.memory import research_memory, fresh_forms


def check_contexts(run):
    """Simulate the pre-audit view. Final labels cannot enter the planning memory."""
    import sqlite3
    from contextlib import closing
    from copy import deepcopy
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE events(step INTEGER PRIMARY KEY, data TEXT)")
        stalled, recent, tried = 0, [], []
        for event, ctx in zip(deepcopy(run["events"]),run["contexts"],strict=True):
            step = event["step"]
            memory = research_memory(db,step)
            actions = ["propose","repair"] if recent and recent[-1]["status"]=="refuted" else ["propose"]
            targets = [e["decision"]["args"].get("target") for e in recent]
            forms = fresh_forms(memory["evaluated_by_target"],tried,correlations(),targets) if stalled>=2 else []
            if ctx != dict(round=step,allowed_actions=actions,memory=memory,fresh_forms=[f.key for f in forms]):
                raise ValueError(f"第 {step} 轮记忆无法复现")
            out = event["outcome"]
            if "holdout" in out:
                out.pop("holdout")
                out.pop("counterexample",None)
                out["kind"] = event["status"] = "pending"
            if "form" in out:
                tried.append(out["form"])
            recent = (recent+[event])[-5:]
            stalled = 0 if out["kind"] in ("refuted","pending") else stalled+1
            db.execute("INSERT INTO events VALUES(?,?)",(step,json.dumps(event)))


def check_data():
    from crp_agent.core.invariants import compute_all
    from crp_agent.config import DATA_DIR, INVARIANTS
    from collections import Counter
    counts = Counter()
    with (DATA_DIR/"dataset_all.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            n = int(row["n"])
            edges = [tuple(map(int,edge.split("-"))) for edge in row["edges"].split(";") if edge]
            if any(not (0<=u<n and 0<=v<n and u!=v) for u,v in edges) or len(
                    {tuple(sorted(e)) for e in edges}) != len(edges):
                raise ValueError(f"非法边表 {row['graph_id']}")
            inv = compute_all(n,edges)
            for k in INVARIANTS:
                if not math.isclose(inv[k],float(row[k]),rel_tol=0,abs_tol=1e-7 if k=="rho" else 0):
                    raise ValueError(f"不变量不符 {row['graph_id']} {k}")
            counts[n]+=1
    if sorted(counts.items())!=list(enumerate([1,2,4,11,34,156,1044,12346,3031,3477,3771,3933],1)):
        raise ValueError("各阶图数量与报告不一致")
    print("已从边表复算",sum(counts.values()),"张图的九项不变量")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-data",action="store_true",help="额外从边表复算全部图不变量")
    if parser.parse_args().check_data:
        check_data()
    paths = sorted((ROOT / "report" / "evidence").glob("inequality_live*.json"))
    if not paths:
        raise SystemExit("缺少不等式实验记录")
    for path in paths:
        run = json.loads(path.read_text(encoding="utf8"))
        if len(run["events"]) != run["settings"]["limit"]:
            raise ValueError("已发布的记录轮数与实验设置不符")
        print(path.stem, run["settings"]["model"])
        verify(run["events"], expanded=False)
        if "contexts" in run:
            check_contexts(run)
            if analyze(run["events"],datasets(False),values)!=run["analysis"]:
                raise ValueError("证据分析与复算不符")
            print("跨轮记忆、修正和整数复核一致")
        if path.stem == "inequality_live02":
            candidate = run["events"][3]["outcome"]
            if candidate["kind"]!="survived":
                raise ValueError("第 4 轮未通过复核")
            with (ROOT/"crp_agent/data/dataset_all.csv").open(encoding="utf8") as f:
                rows=list(csv.DictReader(f))
            for low,high,stage in [(1,8,"discovery"),(9,11,"validation"),(12,12,"holdout")]:
                slack=[int(r["n"])-int(r["alpha"])+int(r["omega"])+1-2*int(r["chi"])
                       for r in rows if low<=int(r["n"])<=high]
                if (len(slack)!=candidate[stage]["count"] or min(slack)<0
                        or slack.count(0)!=candidate[stage]["tight"]):
                    raise ValueError("整数式与浮点拟合检验不符")
                print(stage,len(slack),"张，整数式取等",slack.count(0),"张")

    from check_afternoon import check_afternoon
    afternoon = ROOT / "report" / "evidence" / "afternoon64.json"
    check_afternoon(json.loads(afternoon.read_text(encoding="utf8"))["events"])
