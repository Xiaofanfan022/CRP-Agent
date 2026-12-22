"""Reproduce the linear run statistics and post-run challenges without network calls."""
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
import networkx as nx
from crp_agent.agent_v2 import exploration
from crp_agent.agent_v2.audit import analyze
from crp_agent.agent_v2.inequalities import (compute_all, values, EPS, datasets,
                                              verify, form_for)

# Report appendix labels refer to explicit proofs of the simplified formulae.
PROOFS = {"A":[54,128,238,466,62,84,148,72,1740,216,106],"B":[20,210,256,272,290,528,157,415,279,846,1646,772,1415,1652],"C":[324,1186,463],"D":[52,115,16],"E":[411]}
EVIDENCE = HERE / "evidence"
TESTED = {"refuted", "survived", "holdout_failed"}


def partitions(n, lo=1):
    if n == 0:
        yield ()
    for k in range(lo,n+1):
        for rest in partitions(n-k,k):
            yield (k,)+rest


def family_graphs():
    for n in range(9,25):
        for parts in partitions(n):
            g = nx.disjoint_union_all([nx.complete_graph(k) for k in parts])
            yield "union", parts, g
            if len(parts) not in (1,n):
                yield "multipartite", parts, nx.complement(g)
        for parts in partitions(n-1):
            if len(parts) in (1,n-1):
                continue
            g = nx.disjoint_union_all([nx.complete_graph(k) for k in parts])
            g.add_edges_from((v,n-1) for v in range(n-1))
            yield "cone", parts, g


def stress(candidates):
    examples, hits = {}, Counter()
    counts = Counter()
    for family, parts, g in family_graphs():
        counts[family] += 1
        edges = list(g.edges())
        inv = compute_all(len(g),edges)
        for step, out in candidates.items():
            lhs,rhs,gap = values(out["eq"],inv)
            if gap>EPS:
                hits[step]+=1
                if step not in examples:
                    examples[step] = dict(family=family,parts=parts,graph=inv,edges=edges,
                                          lhs=lhs,rhs=rhs,violation=gap)
    return dict(graphs=sum(counts.values()),families=counts,hits=hits,examples=examples)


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
    write("linear_witnesses.json",result)
    with (EVIDENCE/"linear_progress.csv").open("w",newline="",encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["step","forms","calls","tested","pending_before_finalize"])
        w.writerows(trace)
    labels = {i:k for k,ids in PROOFS.items() for i in ids}
    assert set(labels).isdisjoint(map(int,result["hits"]))
    assert set(labels) <= {e["step"] for e in events if e["status"]=="survived"}
    table = ["# 线性实验的 91 条保留候选","",
        "轮次对应 linear1906.json.gz。下表按原运行的显示精度列式。附录中的证明针对整理后的精确关系。补充检验对原浮点系数计算，图的边表及违反量见 [linear_witnesses.json](linear_witnesses.json)。待研究仅表示本文尚未给出判定。",
        "","|轮次|来源|显示式|取等数 D / V / T|事后分析|","|---:|---|---|---|---|"]
    for row in events:
        if row["status"]!="survived":
            continue
        step,o = row["step"],row["outcome"]
        label = "附录 "+labels[step] if step in labels else "待研究"
        if str(step) in result["examples"]:
            case = result["examples"][str(step)]
            label = str(case["graph"]["n"])+" 阶反例"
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
    if args.replay:
        verify(events,explore=True)
    stats, trace = statistics(events)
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
    result = stress(candidates)
    save_tables(events,stats,trace,result)
    print(stats)
    print("Additional graph tests",result["families"],"refuted",len(result["examples"]))
