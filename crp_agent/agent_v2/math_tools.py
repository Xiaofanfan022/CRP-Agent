"""Bounded graph tools. All success conditions are checked here, never by the LLM."""
import random
from itertools import combinations

import networkx as nx

from ..core.invariants import adjacency_masks, chromatic_number, max_clique_size, independence_number

# goal = (description, n_min, n_max, gap target, test every single deletion)
TASKS = {
    "gap": ("找 χ > ω + 1 的图", 5, 11, 2, False),
    "edges": ("找 m > 5δ + 33 的图，δ 是最小度", 5, 12, 0, False),
    "stable": ("原图与任意删一点后均满足 χ−ω ≥ 2", 10, 12, 2, True),
    "gap3": ("找 χ−ω ≥ 3 的图", 12, 13, 3, False),
    "stable3": ("原图与任意删一点后均满足 χ−ω ≥ 3", 14, 16, 3, True),
    "explore15": ("15 阶，原图与任意删一点后均满足 χ−ω ≥ 3", 15, 15, 3, True),
}
ACTIONS = {"cycle", "random", "circulant", "join", "clique_isolates", "mycielski", "edit"}


def integer(x, lo, hi):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError(f"参数须为 {lo} 至 {hi} 的整数")
    return x


def encode(g):
    return nx.to_graph6_bytes(g, header=False).decode("ascii").strip()


def decode(key):
    return nx.from_graph6_bytes(key.encode("ascii"))


def construct(task, decision, best, seed):
    """Return a graph6 string. Validate sizes before constructing any graph."""
    _, lo, hi, _, _ = TASKS[task]
    action, p = decision["action"], decision["args"]
    if action not in ACTIONS or not isinstance(p, dict):
        raise ValueError("动作不存在或参数不是对象")
    allowed = {
        "cycle": {"n"}, "random": {"n", "percent"}, "circulant": {"n", "distances"},
        "join": {"a", "b"}, "clique_isolates": {"n", "size"}, "mycielski": {"base"},
        "edit": {"toggle"},
    }[action]
    if not allowed <= p.keys() or p.keys() - allowed - {"complement"}:
        raise ValueError("所需参数为 " + ", ".join(sorted(allowed)) + "，另可选 complement")
    if type(p.get("complement", False)) is not bool:
        raise ValueError("complement 必须为布尔值")
    if "n" in p:
        n = integer(p["n"], lo, hi)
    if action == "cycle":
        g = nx.cycle_graph(n)
    elif action == "random":
        g = nx.gnp_random_graph(n, integer(p["percent"], 0, 100) / 100, seed=seed)
    elif action == "circulant":
        ds = p["distances"]
        if not isinstance(ds, list) or len(ds) > n // 2:
            raise ValueError("distances 必须是距离列表")
        ds = [integer(d, 1, n // 2) for d in ds]
        g = nx.empty_graph(n)
        g.add_edges_from((i, (i + d) % n) for d in ds for i in range(n))
    elif action == "join":
        a, b = integer(p["a"], 3, hi), integer(p["b"], 3, hi)
        integer(a + b, lo, hi)
        g = nx.disjoint_union(nx.cycle_graph(a), nx.cycle_graph(b))
        g.add_edges_from((i, j) for i in range(a) for j in range(a, a + b))
    elif action == "mycielski":
        a = integer(p["base"], 3, hi)
        if not lo <= 2*a+1 <= hi:
            raise ValueError(f"base={a} 产生 {2*a+1} 阶图，要求 {lo}≤n≤{hi}")
        g = nx.mycielskian(nx.cycle_graph(a))
    elif action == "clique_isolates":
        size = integer(p["size"], 1, n)
        g = nx.complete_graph(size)
        g.add_nodes_from(range(size, n))
    else:
        if not best:
            raise ValueError("还没有当前最佳图，请先构造图")
        g = decode(best["graph"])
        edits = p["toggle"]
        if not isinstance(edits, list):
            raise ValueError("toggle 需要端点对列表")
        if not 1 <= len(edits) <= 8:
            raise ValueError(f"实际提交 {len(edits)} 对，允许 1 至 8 对。本次未执行，请明确选取 2 到 4 对或换策略。")
        for pair in edits:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ValueError("每条边需要一对端点")
            u, v = (integer(i, 0, len(g) - 1) for i in pair)
            if u == v:
                raise ValueError("禁止自环")
            if g.has_edge(u, v):
                g.remove_edge(u, v)
            else:
                g.add_edge(u, v)
    return encode(nx.complement(g) if p.get("complement") else g)


def measure(g):
    h = nx.convert_node_labels_to_integers(g)
    n = len(h)
    masks = adjacency_masks(n, h.edges())
    return {"n": n, "m": h.size(), "delta": min(dict(h.degree()).values()),
            "chi": chromatic_number(masks, n), "omega": max_clique_size(masks, n),
            "alpha": independence_number(masks, n)}


def evaluate(task, key):
    g = decode(key)
    _, lo, hi, target, robust = TASKS[task]
    integer(len(g), lo, hi)
    rows = []
    for deleted in [None] + (list(g) if robust else []):
        h = g.copy()
        if deleted is not None:
            h.remove_node(deleted)
        v = measure(h)
        margin = (v["chi"] - v["omega"] - target if target else
                  v["m"] - 5 * v["delta"] - 34)
        rows.append(dict(v, deleted=deleted, margin=margin))
    worst = min(rows, key=lambda r: r["margin"])
    return {"graph": key, "original": rows[0], "worst": worst,
            "passed": sum(r["margin"] >= 0 for r in rows), "checks": len(rows),
            "score": worst["margin"], "success": worst["margin"] >= 0, "rows": rows}


def remaining_moves(key, seen):
    """Count untested moves relative to the actual anchor, including past batches."""
    g, known = decode(key), set(seen)
    left = {"add": 0, "remove": 0}
    for u, v in combinations(g, 2):
        h = g.copy()
        remove = h.has_edge(u, v)
        if remove:
            h.remove_edge(u, v)
        else:
            h.add_edge(u, v)
        if encode(h) not in known:
            left["remove" if remove else "add"] += 1
    return left


def sweep(task, decision, seen):
    """Enumerate distance masks at the chosen order. No witness is hard-coded."""
    p = decision["args"]
    if set(p) != {"n"}:
        raise ValueError("sweep 只接收阶数 n")
    n = integer(p["n"], *TASKS[task][1:3])
    known = set(seen)
    keys, scores, top, distances = [], {}, None, None
    for mask in range(1 << (n//2)):
        ds = [j+1 for j in range(n//2) if mask & (1 << j)]
        key = construct(task, {"action":"circulant", "args":{"n":n, "distances":ds}}, {}, 0)
        if key in known:
            continue
        result = evaluate(task, key)
        score = str(result["score"])
        scores[score] = scores.get(score, 0) + 1
        keys.append(key)
        if not top or rank(result) > rank(top):
            top, distances = result, ds
        if result["success"]:
            break
    if not top:
        return {"kind":"duplicate", "detail":f"{n} 阶循环图已覆盖，请换阶或换图族"}, []
    return {"kind":"verified", **top, "batch":keys, "histogram":scores,
            "winning_distances":distances, "family_exhausted":not top["success"]}, keys


def neighborhood(task, decision, best, seen, seed):
    """One model decision buys a bounded batch of exact single-edge experiments."""
    p = decision["args"]
    if not best:
        raise ValueError("还没有最佳图，先生成图再搜索邻域")
    if set(p) != {"mode", "count"} or p["mode"] not in ("add", "remove", "both"):
        raise ValueError("邻域搜索需要 mode=add/remove/both 和整数 count")
    count = integer(p["count"], 1, 120)
    g = decode(best["graph"])
    pairs = list(combinations(g, 2))
    random.Random(seed).shuffle(pairs)
    keys, scores = [], {}
    top = None
    known = set(seen)
    for u, v in pairs:
        exists = g.has_edge(u, v)
        if (exists and p["mode"]=="add") or (not exists and p["mode"]=="remove"):
            continue
        h = g.copy()
        if exists:
            h.remove_edge(u, v)
        else:
            h.add_edge(u, v)
        key = encode(h)
        if key in known:
            continue
        result = evaluate(task, key)
        keys.append(key)
        score = str(result["score"])
        scores[score] = scores.get(score, 0) + 1
        if top is None or rank(result) > rank(top):
            top = result
        if result["success"] or len(keys) >= count:
            break
    if not top:
        return {"kind":"duplicate", "detail":"该方向没有新的单边邻居，请换图或换方向"}, []
    return {"kind":"verified", **top, "batch":keys, "histogram":scores}, keys


def rank(result):
    return result["score"], result["passed"]/result["checks"]


def compact(result):
    view = {k:v for k,v in result.items() if k not in ("rows", "batch")}
    if "rows" in result:
        view["failed_deletions"] = [r["deleted"] for r in result["rows"]
                                    if r["deleted"] is not None and r["margin"] < 0]
    return view


def describe(key):
    g = decode(key)
    # Provide a short editable edge list even for dense graphs.
    invert = g.size() > len(g) * (len(g) - 1) // 4
    return {"non_edges" if invert else "edges": sorted((nx.complement(g) if invert else g).edges())}
