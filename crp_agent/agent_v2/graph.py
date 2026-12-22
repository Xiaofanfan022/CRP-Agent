"""Only planner uses a model. Nodes return partial state updates."""
from typing import TypedDict

from langgraph.graph import StateGraph, START, END

from .math_tools import compact, construct, evaluate, neighborhood, rank, sweep, TASKS, decode


class ResearchState(TypedDict):
    task: str
    queue: list[str]
    step: int
    attempt: int
    limit: int
    best: dict
    seen: list[str]
    recent: list[dict]
    memory: list[dict]
    decision: dict
    candidate: str
    outcome: dict
    errors: int
    exhausted: list[int]
    best_by_n: dict
    inherited: int


def initial(tasks, limit):
    return ResearchState(task=tasks[0], queue=tasks[1:], step=1, attempt=0,
                         limit=limit, best={}, seen=[], recent=[], memory=[], exhausted=[], best_by_n={}, inherited=0,
                         decision={}, candidate="", outcome={}, errors=0)


def build(planner, record, saver):
    def plan(s):
        decision = planner(s)
        return {"decision": decision, "candidate": "", "outcome": {}}

    def route(s):
        action = s["decision"]["action"]
        if action == "abandon":
            return "review"
        if action in ("neighborhood", "sweep"):
            return "search"
        if action == "edit":
            return "modify"
        return "construct"

    def execute(s):
        try:
            key = construct(s["task"], s["decision"], s["best"], seed=20261221+s["step"])
        except (ValueError, TypeError, KeyError) as e:
            return {"outcome": {"kind":"invalid", "detail":str(e)[:180]}}
        if key in s["seen"]:
            return {"outcome":{"kind":"duplicate", "detail":"与本任务已验证图的带标号边表相同，请改变构造"}}
        return {"candidate":key}

    def search(s):
        try:
            if s["decision"]["action"] == "sweep":
                out, keys = sweep(s["task"], s["decision"], s["seen"])
            else:
                out, keys = neighborhood(s["task"], s["decision"], s["best"], s["seen"], 20261221+s["step"])
        except (TypeError, ValueError) as e:
            return {"outcome":{"kind":"invalid", "detail":str(e)}}
        out["tested_now"] = len(keys)
        orders = s.get("exhausted", [])
        if out.get("family_exhausted"):
            orders = orders + [s["decision"]["args"]["n"]]
        return {"outcome":out, "seen":s["seen"]+keys, "exhausted":orders}

    def verify(s):
        result = evaluate(s["task"], s["candidate"])
        return {"outcome":{"kind":"verified", **result}, "seen":s["seen"]+[s["candidate"]]}

    def review(s):
        # This is deterministic evidence compression. The next model turn interprets it.
        d = s["decision"]
        out = s["outcome"] or {"kind":"abandon", "detail":"主动结束本题，未证明不存在"}
        best = s["best"]
        by_n = dict(s.get("best_by_n", {}))
        if out["kind"] == "verified":
            entry = {**compact(out), "origin":d["action"], "step":s["step"], "parameters":d["args"]}
            order = str(out["original"]["n"])
            if order not in by_n or rank(out) > rank(by_n[order]):
                by_n[order] = entry
            if not best or rank(out) > rank(best):
                best = entry
        attempt = s["attempt"] + 1
        errors = s["errors"] + 1 if out["kind"] in ("duplicate", "invalid") else 0
        if out.get("success"):
            status = "达标"
        elif out["kind"] == "abandon":
            status = "主动结束"
        elif errors >= 3:
            status = "连续无效或重复，停止本题"
        elif attempt >= s["limit"]:
            status = "本题步数用尽"
        else:
            status = "继续"
        event = {"step":s["step"], "task":s["task"], "attempt":attempt, "decision":d,
                 "outcome":out, "status":status, "best_step":best.get("step"), "inherited":s.get("inherited",0),
                 "anchor_step":s["best"].get("step") if d["action"] in ("neighborhood","edit") else None}
        record(event)
        history = {"action":d["action"], "args":d["args"], "expected":d["expected"],
                   "observation":compact(out)}
        return {"step":s["step"]+1, "attempt":attempt, "best":best, "errors":errors, "best_by_n":by_n,
                "recent":(s["recent"]+[history])[-4:], "outcome":{**out, "status":status}}

    def advance(s):
        memory = s["memory"] + [{"task":s["task"], "status":s["outcome"]["status"],
                                "best":s["best"], "last_action":s["decision"]["action"]}]
        task = s["queue"][0] if s["queue"] else ""
        prior, seen, exhausted = {}, [], []
        # Reuse only evidence with identical margin definition and permitted order.
        if task and TASKS[task][3:] == TASKS[s["task"]][3:]:
            _, lo, hi, _, _ = TASKS[task]
            prior = {n:b for n,b in s.get("best_by_n", {}).items()
                     if lo <= int(n) <= hi and not b["success"]}
            seen = [k for k in s["seen"] if str(len(decode(k))) in prior]
            exhausted = [n for n in s.get("exhausted", []) if str(n) in prior]
        return {"task":task, "queue":s["queue"][1:], "memory":memory, "best_by_n":prior,
                "best":max(prior.values(), key=rank, default={}), "exhausted":exhausted,
                "attempt":0, "recent":[], "seen":seen, "inherited":len(seen), "errors":0}

    graph = StateGraph(ResearchState)
    graph.add_node("plan", plan)
    graph.add_node("construct", execute)
    graph.add_node("modify", execute)
    graph.add_node("verify", verify)
    graph.add_node("search", search)
    graph.add_edge("search", "review")
    graph.add_node("review", review)
    graph.add_node("advance", advance)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route, ["construct", "modify", "search", "review"])
    for name in ("construct", "modify"):
        graph.add_conditional_edges(name, lambda s: "verify" if s["candidate"] else "review",
                                    ["verify", "review"])
    graph.add_edge("verify", "review")
    graph.add_conditional_edges("review", lambda s: "plan" if s["outcome"]["status"] == "继续" else "advance",
                                ["plan", "advance"])
    graph.add_conditional_edges("advance", lambda s: "plan" if s["task"] else END, ["plan", END])
    return graph.compile(checkpointer=saver)
