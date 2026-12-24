"""Reproduce the linear run statistics and expanded holdout audit without network calls."""
import argparse
from collections import Counter
import csv
import gzip
from fractions import Fraction
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT/".venv"/"crp-v2"), str(ROOT)]
from crp_agent.agent_v2 import exploration
from crp_agent.agent_v2.audit import analyze
from crp_agent.agent_v2.inequalities import (audit_event, values, EPS, datasets,
                                              verify, form_for)

# Internal proof groups A-D use small rational coefficients. E uses exact decimals.
PROOFS = {"A":[54,128,238,466,62,84,148,72,1740,216,106],"B":[20,210,256,272,290,528,157,415,279,846,1646,772,1415,1652],"C":[324,1186,463],"D":[52,115,16],"E":[411]}
EVIDENCE = HERE / "evidence"
TESTED = {"refuted", "survived", "holdout_failed"}


def statistics(events):
    seen = set()
    bank, reuse = {}, Counter()
    trace, stages = [], Counter()
    by_source = {"model": Counter(), "rule": Counter()}
    cross = 0
    for idx, event in enumerate(events, 1):
        assert event["step"] == idx
        o, d = event["outcome"], event["decision"]
        who = by_source[d.get("origin","model")]
        who["rounds"] += 1
        kind = event["status"]
        assert kind == o["kind"]
        entries = list(o.get("screened", []))
        # If the batch was exhausted, its last rejection is already in screened.
        if kind not in ("duplicate","invalid") and len(entries)<o.get("batch_size",1):
            entries.append(dict(form=form_for(d).key,kind=kind))
        assert len(entries) == o.get("batch_size",int(kind not in ("duplicate","invalid")))
        for item in entries:
            assert item["form"] not in seen
            seen.add(item["form"])
            stages[item["kind"]] += 1
        who["forms"] += len(entries)
        who["tested"] += kind in TESTED
        who["pending"] += kind in ("holdout_failed","survived")
        who["survived"] += kind == "survived"
        if kind == "refuted":
            w = o["counterexample"]
            key = (w["inv"]["n"],tuple(map(tuple,w["edges"])))
            if w["source"] == "bank":
                prior = bank[key]
                reuse[prior] += 1
                cross += events[prior-1]["decision"]["args"]["target"] != d["args"]["target"]
            else:
                bank[key] = idx
        assert event["calls_so_far"] == by_source["model"]["rounds"]
        trace.append([idx,len(seen),event["calls_so_far"],sum(stages[k] for k in TESTED),
                      stages["survived"]+stages["holdout_failed"]])
    assert seen == {key for b in exploration.catalogue().values() for key,_ in b}
    audit = analyze(events,datasets(),values)
    repairs = Counter()
    for r in audit["repairs"]:
        result = events[r["step"]-1]["status"]
        repairs[result + ("_cleared" if r["new_violation"]<=EPS else "_failed")] += 1
    return dict(by_source=by_source,forms=stages,repair_cases=repairs,bank_reuse=reuse,
                cross_target=cross,integer_checks=Counter(t["status"] for t in audit["integer_checks"].values()),
                tokens=events[-1]["tokens_counted"]),trace


def save_tables(events, stats, trace, result):
    def write(name, data):
        (EVIDENCE/name).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n",encoding="utf8")
    write("linear_stats.json",stats)
    write("linear_holdout_failures.json",result)
    with (EVIDENCE/"linear_progress.csv").open("w",newline="",encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["step","forms","calls","tested","pending_before_finalize"])
        w.writerows(trace)
    labels = {i:k for k,ids in PROOFS.items() for i in ids}
    assert set(labels).isdisjoint(map(int,result))
    assert set(labels) <= {e["step"] for e in events if e["status"]=="survived"}
    table = ["# 线性实验的 63 条保留候选","",
        "以原始决策和完整系数复核 95 条公式。扩展留出集含 24,129 条记录，[32 条未通过的公式及反例](linear_holdout_failures.json)另列。下表保留程序显示精度，证明状态以[报告](../main.pdf)附录 A、B 的整理式为准。待证明仅表示本项目尚未判定。",
        "","|轮次|来源|显示式|取等数 D / V / T|事后分析|","|---:|---|---|---|---|"]
    for row in events:
        if row["status"]!="survived":
            continue
        step,o = row["step"],row["outcome"]
        label = "已证明（附录 A）" if step in labels else "待证明（附录 B）"
        counts=" / ".join(str(o[k]["tight"]) for k in ("discovery","validation","holdout"))
        source="规则" if row["decision"].get("origin")=="rule" else "模型"
        table.append(f"|{step}|{source}|`{o['formula']}`|{counts}|{label}|")
    (EVIDENCE/"linear_candidates.md").write_text("\n".join(table)+"\n",encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true",help="also solve all 10,368 LP forms again")
    args = parser.parse_args()
    run = json.loads(gzip.decompress((EVIDENCE/"linear1906.json.gz").read_bytes()))
    events = run["events"]
    assert len(events)==1906 and run["settings"]["explore"]
    stress_ids = json.loads((EVIDENCE/"linear_witnesses.json").read_text(encoding="utf8"))["hits"]
    candidates = {str(e["step"]): e["outcome"] for e in events if e["status"]=="survived"}
    for group in "ABCD":
        for no in PROOFS[group]:
            eq = candidates[str(no)]["eq"]
            def rational(v):
                approx = float(Fraction(v).limit_denominator(12))
                assert abs(approx-v) <= 1e-9
                return approx
            simple = dict(eq,coef={k:rational(v) for k,v in eq["coef"].items()}, b=rational(eq["b"]))
            assert all(values(simple,table)[2].max() <= EPS for table in datasets())
    assert candidates["411"]["formula"]=="rho <= 0.21428206chi + 0.15799927m + 1.4611626"
    from check_afternoon import exact_small_graphs
    exact_small_graphs(linear=True)
    table = datasets()[2]
    failures = {}
    for e in events:
        if e["status"] not in ("survived", "holdout_failed"):
            continue
        previous = e["status"]
        audit_event(e, table)
        if e["status"] == "holdout_failed":
            out = e["outcome"]
            failures[str(e["step"])] = dict(original_status=previous, formula=out["formula"],
                violations=out["holdout"]["violations"], witness=out["counterexample"])
        else:
            assert previous == "survived"
    assert len(failures)==32 and sum(e["status"]=="survived" for e in events)==63
    assert {int(k) for k,v in failures.items() if v["original_status"]=="survived"} == set(map(int,stress_ids))
    stats, trace = statistics(events)
    original = len(datasets(False)[2])
    retained = stats["forms"]["survived"]
    proved = len({i for ids in PROOFS.values() for i in ids})
    stats["holdout"] = dict(original=original, structural=len(table)-original,
                            records=len(table), tested=len(failures)+retained, failed=len(failures),
                            retained=retained, proved=proved, unresolved=retained-proved)
    save_tables(events,stats,trace,failures)
    print(stats)
    if args.replay:
        verify(events,explore=True)
