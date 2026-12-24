"""Post-run checks for the 64-step trace. Never rewrite a recorded verdict."""
import csv
from collections import Counter
from fractions import Fraction as F

import networkx as nx

from crp_agent.agent_v2.inequalities import probe, verify, witness
from crp_agent.config import DATA_DIR


def require(ok, message):
    if not ok:
        raise ValueError(message)


# These are the DISPLAYED decimals in step 43, interpreted as exact rationals.
A, B, C = map(F, ("0.21428206", "0.15799927", "1.4611626"))


def remaining_pairs():
    for k in (1, 2, 5):
        require((1-F(1, k))/(2*B) < A*k+C, "continuous bound")
    require(1/(2*B*5*6) < A, "tail in k")
    pairs = set()
    for k in (3, 4):
        p = 1-F(1, k)
        require(B*(A*k+19*B+C) > p, "quadratic tail in m")
        # At k=4 the quadratic is still negative at 19. Check 20 before
        # using monotonicity to exclude all larger integer edge counts.
        for m in range(1, 21):
            bound = A*k+B*m+C
            gap = p-bound**2/(2*m)
            if gap > 0:
                pairs.add((k, m))
                cap = F(2 if k == 3 else 6 if m == 19 else 18, 1000)
                require(bound > 4 and gap < cap, "weight bounds")
    require(pairs == {(3, 13), (3, 14)} | {(4, m) for m in range(11, 20)}, "pair list")
    require(2*B/(F("5.34")+2*B) > F(".055"), "minimum vertex weight")
    return pairs


def check_positive(n, edges, bound):
    """Sylvester criterion on denominator * (bound I - adjacency), integer arithmetic."""
    matrix = [[bound.numerator if i == j else 0 for j in range(n)] for i in range(n)]
    for i, j in edges:
        matrix[i][j] = matrix[j][i] = -bound.denominator
    previous = 1
    for i in range(n):
        pivot = matrix[i][i]
        require(pivot > 0, "nonpositive leading minor")
        for j in range(i+1, n):
            for k in range(i+1, n):
                num = pivot*matrix[j][k] - matrix[j][i]*matrix[i][k]
                matrix[j][k], rem = divmod(num, previous)
                require(rem == 0, "inexact Bareiss step")
        previous = pivot


def exact_small_graphs(*, linear=False):
    pairs = remaining_pairs()
    counts = Counter()
    checked = 0
    with (DATA_DIR/"dataset_all.csv").open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            n = int(row["n"])
            if n > 8:
                continue
            counts[n] += 1
            edges = [tuple(map(int, e.split("-"))) for e in row["edges"].split(";") if e]
            m = len(edges)
            k = int(row["chi"])
            require(16*int(row["alpha"]) >= 7*n-m-12, "smaller counterexample to step 23")
            if (k, m) in pairs:
                check_positive(n, edges, A*k+B*m+C)
                checked += 1
    require([counts[i] for i in range(1, 9)] == [1,2,4,11,34,156,1044,12346], "small graph counts")
    if linear:
        print("线性实验第 411 轮显示式正定检验", checked, "张")
    else:
        print("第 23 轮整数式核对", sum(counts.values()), "张小图，第 43 轮显示式正定检验", checked, "张")


def check_afternoon(events):
    require([e["step"] for e in events] == list(range(1, 65)), "64-step trace")
    verify(events, expanded=False)
    stats = Counter((e["decision"].get("origin", "model"), e["status"]) for e in events)
    labels = ("duplicate", "equivalent", "degenerate", "dominated", "refuted", "survived")
    for origin, expected in (("model", [18,16,4,2,8,4]), ("rule", [0,3,5,2,2,0])):
        require([stats[origin, s] for s in labels] == expected, origin)
    bank = [e["step"] for e in events if e["outcome"].get("counterexample",{}).get("source") == "bank"]
    require(bank == [3,8,10,11,22,34,46], "bank reuse")
    kept = {e["step"]: e["outcome"] for e in events if e["status"] == "survived"}
    require(list(kept) == [23,28,43,54], "survivors")
    require(kept[43]["formula"] == "rho <= 0.21428206chi + 0.15799927m + 1.4611626", "display precision")
    eq = kept[23]["eq"]
    graph = nx.disjoint_union(nx.complete_graph(4), nx.complete_graph(5))
    small = witness(eq, 9, list(graph.edges()), "post-run")
    extra = probe(eq, "dense", 23, extended=True)
    require(abs(small["violation"]-3/16) < 1e-7 and extra["count"] == 1
            and abs(extra["counterexample"]["violation"]-.75) < 1e-7, "step 23 counterexamples")
    print("反例库命中轮次", bank, "第 23 轮补充反例违反量", small["violation"], extra["counterexample"]["violation"])
    exact_small_graphs()
