"""Graph invariant conjectures. The LLM chooses structure, never fitted coefficients."""
from functools import lru_cache
from typing import TypedDict
import random

import networkx as nx
import numpy as np
import pandas as pd
from langgraph.graph import StateGraph, START, END

from ..config import DATA_DIR, INVARIANTS
from ..core.forms import Form, solve_form
from ..core.informativeness import dominated_by
from ..core.invariants import compute_all
from .planner import Planner
from . import exploration
from .memory import fresh_forms, research_memory

EPS = 1e-7
TASK = "inequalities"
STRATEGIES = ("color", "dense", "sparse", "random")
SYSTEM = """研究非空有限简单图的普遍不等式。每轮提出一个有数学动机的新形式，程序在1至8阶枚举图上拟合系数。
目标变量单独在左，le表示目标≤右边，ge表示目标≥右边；右边各项由符号乘非负待定系数，另有自由截距。
变量 n顶点数 m边数 Delta最大度 delta最小度 alpha独立数 omega团数 chi色数 nu最大匹配数 rho邻接谱半径。
只返回JSON，格式为 {"action":"propose","args":{"target":"变量名","direction":"le","predictors":["变量名","变量名"],"signs":[1,-1],"strategy":"color"},"reason":"数学动机","expected":"预期边界或易失效图族","feedback":"怎样使用已有实验结果"}。
predictors取1至3个互异非目标变量，signs逐项取1或-1。strategy取color(奇圈、联图、Mycielski)、dense(团和孤点)、sparse(星形和二部图)、random(随机图)。
首轮从色数和团数的关系出发。若上一条被反例推翻，优先用action=repair保留其目标和方向、改变预测项或符号，具体说明反例如何促使修正。
严格遵守 allowed_actions。repair 只在紧接反例时可用，其他情况必须用 propose。recent_forms 的每个符号对应一个变量，交换顺序或只换验证策略仍属重复。
memory 中 pending_examples 已通过构造与验证样本，尚未最终复核，不得当作反例；refuted_examples 才是已推翻的公式。
连续两轮未产生可检验的新式时，优先按 fresh_forms 的未试形式换方向，仍需自己选择策略和解释依据。不要将模型预期当作实测结果，反馈中通过只表示有限检验。"""


@lru_cache(maxsize=1)
def base_tables():
    data = pd.read_csv(DATA_DIR / "dataset_all.csv", keep_default_na=False)
    return tuple(data[mask].reset_index(drop=True) for mask in
                 (data.n <= 8, data.n.between(9, 11), data.n == 12))


@lru_cache(maxsize=2)
def datasets(expanded=True):
    """Final audit only. Archived tasks without a version use the original table."""
    D,V,T = base_tables()
    if not expanded:
        return D,V,T
    structural = pd.read_csv(DATA_DIR / "holdout_structural.csv.gz", keep_default_na=False,
                             float_precision="round_trip")
    if len(structural) != 20196 or not structural.n.between(9,24).all():
        raise ValueError("结构留出表不完整")
    return D,V,pd.concat([T,structural], ignore_index=True)


def audit_event(event, table):
    """Classify a pending formula, or replay a previous final decision in memory."""
    out = event["outcome"]
    if out["kind"] not in ("pending","survived","holdout_failed"):
        raise ValueError("仅复核进入留出阶段的公式")
    stats = check_table(out["eq"],table,"holdout")
    out["holdout"] = stats
    out.pop("counterexample",None)
    if "counterexample" in stats:
        out.update(kind="holdout_failed",counterexample=stats["counterexample"])
    else:
        out["kind"]="survived"
    event["status"]=out["kind"]


@lru_cache(maxsize=1)
def product_discovery():
    # Only the discovery table is extended for the LP. Compute held-out
    # products on demand at finalization, never for generating a proposal.
    df = base_tables()[0]
    return df.assign(**{k: exploration.feature(df, k) for k in exploration.PRODUCTS})


@lru_cache(maxsize=1)
def correlations():
    return base_tables()[0][INVARIANTS].corr(method="spearman")


@lru_cache(maxsize=1)
def discovery():
    df = base_tables()[0]
    corr = correlations()
    pairs = sorted(((a,b,round(float(corr.loc[a,b]),3)) for i,a in enumerate(INVARIANTS)
                    for b in INVARIANTS[i+1:]), key=lambda x:-abs(x[2]))
    return {"graphs":len(df),"strong_correlations":pairs[:8]}


def form_for(d, *, quadratic=False):
    a = d["args"]
    t, direction = a["target"], a["direction"]
    ps, ss = a["predictors"], a["signs"]
    if (d["action"] not in ("propose","repair") or t not in INVARIANTS
            or direction not in ("le","ge") or a["strategy"] not in STRATEGIES
            or not isinstance(ps,list) or not isinstance(ss,list)
            or not 1 <= len(ps) == len(ss) <= 3
            or any(not isinstance(x, str) for x in ps)
            or any(type(x) is not int or x not in (-1,1) for x in ss)):
        raise ValueError("检查变量、符号、方向与策略")
    normalized = []
    products = 0
    for term in ps:
        factors = term.split("*")
        if len(factors) not in (1, 2) or any(x not in INVARIANTS or x == t for x in factors):
            raise ValueError("各项只能使用目标以外的图不变量")
        products += len(factors)-1
        normalized.append("*".join(sorted(factors)))
    if products != int(quadratic) or len(set(normalized)) != len(ps):
        raise ValueError("二次模式要求恰好一项乘积，线性模式不允许乘积，各项不能重复")
    pairs = sorted(zip(normalized,ss))
    return Form(t, tuple(p for p,_ in pairs), tuple(s for _,s in pairs), direction)


def canonical(eq):
    # Write lhs-rhs <= 0, normalize by a positive scale, retain orientation.
    a = {eq["target"]:1, **{k:-v for k,v in eq["coef"].items()}}
    basis = INVARIANTS
    if any("*" in k for k in a):
        basis = [*INVARIANTS, *exploration.PRODUCTS]
    v = np.array([a.get(k,0) for k in basis]+[-eq["b"]], dtype=float)
    v /= max(abs(v))
    if eq["direction"] == "ge":
        v *= -1
    return ",".join(str(round(x*1e8)) for x in v)


def formula(eq):
    terms = [(a,k) for k,a in eq["coef"].items()] + [(eq["b"],"")]
    rhs = ""
    for a,k in terms:
        if abs(a) < 1e-9:
            continue
        sign = (" - " if a < 0 else " + ") if rhs else ("-" if a < 0 else "")
        rhs += sign + ("" if k and abs(abs(a)-1)<1e-9 else f"{abs(a):.8g}") + k
    return eq["target"] + (" <= " if eq["direction"]=="le" else " >= ") + (rhs or "0")


def values(eq, data):
    lhs = data[eq["target"]]
    rhs = eq["b"] + sum(a*exploration.feature(data,k) for k,a in eq["coef"].items())
    return lhs, rhs, (lhs-rhs if eq["direction"]=="le" else rhs-lhs)


def witness(eq,n,edges,source):
    inv = compute_all(n, edges)
    lhs,rhs,gap = values(eq, inv)
    return {"source":source, "edges":[list(e) for e in edges], "inv":inv,
            "lhs":lhs, "rhs":rhs, "violation":gap}


def check_table(eq,df,stage):
    gap = np.asarray(values(eq,df)[2])
    i = int(gap.argmax())
    stats = {"count":len(df), "violations":int((gap>EPS).sum()),
             "tight":int((abs(gap)<=EPS).sum()), "max_violation":float(gap[i])}
    if gap[i] > EPS:
        row = df.iloc[i]
        edges = [tuple(map(int,x.split("-"))) for x in row.edges.split(";") if x]
        w = witness(eq,int(row.n),edges,stage)
        if w["violation"] <= EPS:
            raise RuntimeError("CSV 与反例重算不一致，请核对数据")
        stats["counterexample"] = w
    return stats


def graphs(strategy,seed):
    # Hold out order 12 until the final audit.
    if strategy=="color":
        yield nx.mycielskian(nx.cycle_graph(5))
        for a,b in [(5,5),(5,9),(7,7)]:
            g = nx.disjoint_union(nx.cycle_graph(a),nx.cycle_graph(b))
            g.add_edges_from((u,v) for u in range(a) for v in range(a,a+b))
            yield g
    elif strategy in ("dense","sparse"):
        for n in (9,10,11,13,14):
            for i in range(n//2+1):
                if strategy=="dense":
                    yield nx.disjoint_union(nx.complete_graph(n-i), nx.empty_graph(i))
                else:
                    yield nx.complete_bipartite_graph(i,n-i)
    rng = random.Random(seed)
    for _ in range(48):
        yield nx.gnp_random_graph(rng.choice([9,10,11,13,14]), rng.uniform(.05,.95),
                                  seed=rng.randrange(2**30))


def probe(eq, strategy, step, *, extended=False):
    if extended:
        for extra, g in enumerate(exploration.additional_graphs(), 1):
            w = witness(eq, len(g), list(g.edges()), "disjoint")
            if w["violation"] > EPS:
                return {"count":extra, "counterexample":w}
    else:
        extra = 0
    for i,g in enumerate(graphs(strategy,step),1+extra):
        w = witness(eq,len(g),list(g.edges()),strategy)
        if w["violation"] > EPS:
            return {"count":i,"counterexample":w}
    return {"count":i}


class ResearchPlanner(Planner):
    system = SYSTEM

    def __init__(self, db, config, directory, deadline):
        super().__init__(db, config, directory, deadline)
        if config.get("quadratic"):
            self.system = SYSTEM.replace("首轮从色数和团数的关系出发。", """本次探索二次不等式。predictors 中必须恰有一个乘积项，另可有零至两个线性项。
乘积用星号连接两个变量，可为平方。目标变量不能出现在任何因子中。例：target 为 m 时 predictors 可为 ["chi*chi","chi"]，signs 为 [1,-1]。
首轮从最优着色的异色类之间必须有边出发研究边数下界。后续若乘积项系数为零，尝试改变乘积或符号。""")

    def __call__(self, s):
        if self.cfg.get("explore"):
            self.before_step()
            if s["stalled"] >= 2 and not self.db.execute(
                    "SELECT 1 FROM calls WHERE step=? OR status='pending'", (s["step"],)).fetchone():
                first = next(exploration.choices(s["forms"], s["step"], 1,
                                                 quadratic=self.cfg.get("quadratic",False)))
                return exploration.proposal(first, s["stalled"])
            return super().__call__(s)
        if (self.cfg.get("guided") and self.cfg["mode"]=="run"
                and s["stalled"] in (3,6,9)):
            self.before_step()
            # Do not substitute a rule for a cached or interrupted paid decision.
            if not self.db.execute("SELECT 1 FROM calls WHERE step=? OR status='pending'",
                                   (s["step"],)).fetchone():
                memory = research_memory(self.db, s["step"])
                recent_targets = [m["args"].get("target") for m in s["recent"]]
                choices = fresh_forms(memory["evaluated_by_target"], s["forms"],
                                      correlations(), recent_targets)
                if choices:
                    form = choices[0]
                    strategy = {"chi":"color","omega":"color","alpha":"sparse",
                                "nu":"sparse","m":"dense","rho":"dense"}.get(form.target,"random")
                    return dict(action="propose", origin="rule",
                                args=dict(target=form.target,direction=form.direction,
                                          predictors=list(form.predictors),signs=list(form.signs),
                                          strategy=strategy),
                                feedback=f"连续 {s['stalled']} 轮未产生新反例或待复核候选",
                                reason="按目标覆盖次数与秩相关选择未尝试的形式",
                                expected="用另一组变量检验边界，相关性不保证不等式成立")
        return super().__call__(s)

    def observation(self,s):
        prev = s["recent"][-1] if s["recent"] else {}
        actions = ["propose","repair"] if prev.get("kind")=="refuted" else ["propose"]
        used = [m["args"].get("target") for m in s["recent"]]
        suggestions = [t for t in INVARIANTS if t not in used] if s["stalled"]>=2 else []
        memory = research_memory(self.db, s["step"])
        options = fresh_forms(memory["evaluated_by_target"], s["forms"], correlations(), used) if suggestions else []
        if self.cfg.get("explore") and s["step"]>1:
            options = list(exploration.choices(s["forms"], s["step"], 4,
                                               quadratic=self.cfg.get("quadratic",False)))
            suggestions = list(dict.fromkeys(f.target for f in options))
        return {"round":s["step"],"allowed_actions":actions,"suggested_targets":suggestions,
                "memory":memory, "fresh_forms":[f.key for f in options],
                "data":discovery(),"recent":s["recent"],
                "recent_forms":s["forms"][-24:], "stored_counterexamples":len(s["bank"])}

    def offline(self,s):
        options = [("chi",["omega"],[1]),("chi",["n","alpha"],[1,-1]),
                   ("alpha",["n","nu"],[1,-1]),("m",["delta"],[1]),
                   ("chi",["rho"],[1]),("m",["nu"],[1])]
        t,p,sg = options[(s["step"]-1)%len(options)]
        return {"action":"repair" if s["step"]==2 else "propose",
                "args":dict(target=t,direction="le",predictors=p,signs=sg,strategy="color"),
                "reason":"离线演练","expected":"检验候选","feedback":"预设动作"}


class State(TypedDict):
    step:int
    limit:int
    task:str
    decision:dict
    forms:list
    keys:list
    recent:list
    bank:list
    result:dict
    stalled:int


def initial(tasks,limit):
    return dict(task=TASK,step=1,limit=limit,forms=[],keys=[],recent=[],bank=[],
                decision={},result={},stalled=0)

def build(planner,record,saver,*,audit=True):
    D,V,_ = base_tables()
    explore = getattr(planner, "cfg", {}).get("explore", False)
    quadratic = getattr(planner, "cfg", {}).get("quadratic", False)
    if quadratic:
        D = product_discovery()

    def propose(s):
        return {"decision":planner(s),"result":{}}

    def fit_one(s):
        d = s["decision"]
        try:
            f = form_for(d, quadratic=quadratic)
            if d["action"] == "repair":
                prev = s["recent"][-1] if s["recent"] else {}
                if prev.get("kind")!="refuted" or (prev["target"],prev["direction"])!=(f.target,f.direction):
                    raise ValueError("repair 须紧接反例且保持目标和方向，否则用 propose")
        except (KeyError,TypeError,ValueError) as e:
            return {"result":dict(kind="invalid",detail=str(e))}
        if f.key in s["forms"]:
            return {"result":dict(kind="duplicate",detail=f.key)}
        update = {"forms":s["forms"]+[f.key]}
        sol = solve_form(D,f)
        if not sol or sol.trivial:
            return {**update,"result":dict(kind="degenerate",detail="求解失败或所有变量系数为零")}
        eq = dict(target=f.target,direction=f.direction,coef=sol.signed_coefs(),b=sol.intercept)
        if quadratic and not any("*" in k and abs(v)>=1e-9 for k,v in eq["coef"].items()):
            return {**update,"result":dict(kind="linearized",detail="乘积项系数为零，退回线性形式")}
        key = canonical(eq)
        out = dict(kind="candidate",form=f.key,eq=eq,formula=formula(eq),
                   discovery=check_table(eq,D,"discovery"),mean_slack=sol.mean_slack,
                   inactive=[k for k,v in eq["coef"].items() if abs(v)<1e-9])
        if out["discovery"]["violations"]:
            out.update(kind="numerical",detail="拟合约束复核失败")
        elif key in s["keys"]:
            out.update(kind="equivalent",detail="与已拟合关系数值等价")
        else:
            update["keys"]=s["keys"]+[key]
            fact = dominated_by(D,sol,tol=EPS)
            if fact:
                out.update(kind="dominated",detail="发现集上受以下界支配："+fact)
        return {**update,"result":out}

    def fit(s):
        if not explore or s["decision"].get("policy") != exploration.POLICY:
            return fit_one(s)
        # Each batch is deterministic given the pre-step state. An interrupted
        # fit can be rerun without another paid call or consuming the holdout.
        partial = dict(s)
        rejected = []
        for form in exploration.choices(s["forms"], s["step"], quadratic=quadratic):
            partial["decision"] = exploration.proposal(form, s["stalled"])
            partial.update(fit_one(partial))
            out = partial["result"]
            if out["kind"] == "candidate":
                break
            rejected.append({"form":form.key, "kind":out["kind"]})
        out["screened"] = rejected
        out["batch_size"] = len(partial["forms"]) - len(s["forms"])
        return {k: partial[k] for k in ("forms","keys","decision","result")}

    def check(s):
        out = dict(s["result"])
        eq = out["eq"]
        for w in s["bank"]:
            lhs,rhs,v = values(eq,w["inv"])
            if v > EPS:
                out.update(kind="refuted",counterexample={**w,"source":"bank","lhs":lhs,"rhs":rhs,"violation":v})
                return {"result":out}
        stats = probe(eq,s["decision"]["args"]["strategy"],s["step"],extended=explore)
        out["tested"]=stats["count"]
        if "counterexample" not in stats:
            stats = check_table(eq,V,"validation")
            out["validation"] = stats
        if "counterexample" in stats:
            out.update(kind="refuted",counterexample=stats["counterexample"])
        else:
            out["kind"]="pending"
        return {"result":out}

    def review(s):
        out,d = s["result"],s["decision"]
        w = out.get("counterexample")
        bank = s["bank"]
        if w and w["source"]!="bank":
            bank = bank+[w]
        memo = {k:out[k] for k in ("kind","formula","inactive","detail") if k in out}
        if "eq" in out:
            memo.update(target=out["eq"]["target"],direction=out["eq"]["direction"])
        if w:
            memo["evidence"]={k:v for k,v in w.items() if k!="edges"}
        memo["round"]=s["step"]
        memo["args"]=d["args"]
        if d.get("origin")=="rule":
            memo["origin"]="rule"
        stalled = 0 if out["kind"] in ("refuted","pending") else s["stalled"]+1
        record(dict(step=s["step"],task=TASK,decision=d,outcome=out,
                    status=out["kind"],parent=s["step"]-1 if d["action"]=="repair" else None))
        return {"step":s["step"]+1,"recent":(s["recent"]+[memo])[-5:],"bank":bank,"stalled":stalled}

    def finalize(s):
        # Kept out of the planning state. Re-running this node is idempotent.
        if not audit:
            return {"task":""}
        import json
        rows = planner.db.execute("SELECT data FROM events ORDER BY step").fetchall()
        updates = []
        for (data,) in rows:
            event = json.loads(data)
            out = event["outcome"]
            if out["kind"] != "pending":
                continue
            audit_event(event, datasets(planner.cfg.get("expanded_holdout", True))[2])
            updates.append((json.dumps(event,ensure_ascii=False),event["step"]))
        # Atomic audit: a crash cannot expose a mixture of pending and final events.
        with planner.db:
            planner.db.executemany("UPDATE events SET data=? WHERE step=?", updates)
        return {"task":""}

    def after_review(s):
        if s["step"] > s["limit"]:
            return "finalize"
        if explore:
            return "finalize" if len(s["forms"]) >= exploration.size(quadratic) else "propose"
        return "finalize" if s["stalled"] >= 10 else "propose"

    g=StateGraph(State)
    for fn in (propose,fit,check,review,finalize):
        g.add_node(fn.__name__,fn)
    g.add_edge(START,"propose")
    g.add_edge("propose","fit")
    g.add_conditional_edges("fit",lambda s:"check" if s["result"]["kind"]=="candidate" else "review", ["check","review"])
    g.add_edge("check","review")
    g.add_conditional_edges("review",after_review, ["finalize","propose"])
    g.add_edge("finalize",END)
    return g.compile(checkpointer=saver)


LABELS = dict(invalid="参数无效",duplicate="重复形式",degenerate="退化或无解",numerical="数值异常",
              linearized="乘积项失效",
              equivalent="等价关系",dominated="样本上受支配",refuted="已推翻",pending="待留出复核",
              survived="暂未推翻",holdout_failed="留出集推翻")


def report(items,cfg,status,usage):
    from collections import Counter
    counts = Counter(e["status"] for e in items)
    lines = ["# 图不变量不等式研究记录","",usage,"",status,
             "、".join(f"{LABELS[k]} {v}" for k,v in counts.items()),"",
             "发现集 n≤8；验证集 n=9–11；留出集 n=12。显示式为近似，完整系数和反例见 trace.jsonl。"]
    if cfg.get("explore"):
        batches = [e["outcome"] for e in items if e["decision"].get("policy")==exploration.POLICY]
        attempted = sum(e["outcome"].get("batch_size", 1) for e in items
                        if e["status"] not in ("invalid","duplicate"))
        valid = sum(counts[k] for k in ("refuted","pending","holdout_failed","survived"))
        total = exploration.size(cfg.get("quadratic",False))
        mode = "二次探索" if cfg.get("quadratic") else "多方向探索"
        lines.append(f"{mode} · 已拟合 {attempted}/{total} 个形式，进入反例检验 {valid} 条。"
                     f"自动筛选 {len(batches)} 批，尝试 {sum(b['batch_size'] for b in batches)} 个形式。")
        if attempted >= total:
            lines.append("当前形式空间已遍历。")
    elif len(items)>=10 and all(e["status"] not in ("refuted","pending","survived","holdout_failed") for e in items[-10:]):
        lines.append("连续十轮没有进入有效检验，停止本次探索。")
    for e in items:
        d,o=e["decision"],e["outcome"]
        origin = "停滞探索规则" if d.get("origin")=="rule" else ("预设脚本" if cfg["mode"]=="demo" else "模型")
        lines.extend(["",f"## 第 {e['step']} 轮 · {LABELS[o['kind']]} · {origin}",
                      "",f"- 动作 {d['action']}，参数 {d['args']}",f"- 反馈 {d['feedback']}",
                      f"- 动机 {d['reason']}",f"- 预期 {d['expected']}"])
        if "batch_size" in o:
            lines.append(f"- 本地筛选 {o['batch_size']} 个形式，排除 {len(o['screened'])} 个。明细见 trace.jsonl。")
        if "formula" in o:
            lines.append(f"- 拟合式 {o['formula']}，发现集取等 {o['discovery']['tight']}，零系数项 {o['inactive']}")
        if "detail" in o:
            lines.append("- "+o["detail"])
        if "tested" in o:
            lines.append(f"- 主动搜索 {o['tested']} 张")
        for k,name in [("validation","验证集"),("holdout","留出集")]:
            if k in o:
                lines.append(f"- {name}违反 {o[k]['violations']}/{o[k]['count']}，取等 {o[k]['tight']}")
        if w:=o.get("counterexample"):
            lines.append(f"- 反例 {w['source']}，左 {w['lhs']:.9g}，右 {w['rhs']:.9g}，违反量 {w['violation']:.9g}，{w['inv']}")
    return "\n".join(lines)


def verify(items, *, explore=False, quadratic=False, expanded=True):
    """Replay the recorded decisions without network access or paid calls."""
    import json
    import sqlite3
    from contextlib import closing

    if not items:
        raise ValueError("没有可复核的轮次")
    if [e["step"] for e in items] != list(range(1,len(items)+1)):
        raise ValueError("轮次缺失或顺序错误")

    def matches(x,y):
        if isinstance(x,dict):
            return isinstance(y,dict) and x.keys()==y.keys() and all(matches(x[k],y[k]) for k in x)
        if isinstance(x,list):
            return isinstance(y,list) and len(x)==len(y) and all(matches(a,b) for a,b in zip(x,y))
        if isinstance(x,float):
            return isinstance(y,(float,int)) and abs(x-y)<=EPS
        return x==y

    class Replay:
        def __call__(self,state):
            return items[state["step"]-1]["decision"]

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE events(step INTEGER PRIMARY KEY, data TEXT)")
        planner=Replay()
        planner.cfg={"expanded_holdout":expanded,"explore":explore,"quadratic":quadratic}
        planner.db=db

        def record(event):
            db.execute("INSERT INTO events VALUES(?,?)",(event["step"],json.dumps(event)))

        graph=build(planner,record,None,audit=not any(e["status"]=="pending" for e in items))
        graph.invoke(initial([TASK],len(items)),{"recursion_limit":max(10000, 5*len(items)+10)})
        actual=[json.loads(row[0]) for row in db.execute("SELECT data FROM events ORDER BY step")]
        if len(actual)!=len(items):
            raise ValueError("停滞后存在多余记录")
        for expected,replayed in zip(items,actual):
            for k in ("task","parent","status","outcome","decision"):
                if not matches(replayed[k],expected[k]):
                    raise ValueError(f"第{expected['step']}轮 {k} 与复算不一致")
    print(f"已按保存的决策重放 {len(items)} 轮，拟合、搜索、样本统计与记录一致。")
