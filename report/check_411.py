"""Finite check for the displayed inequality from linear round 411."""
import csv
from collections import Counter
from fractions import Fraction as F


from crp_agent.config import DATA_DIR


def require(ok, message):
    if not ok:
        raise ValueError(message)


# These are the DISPLAYED decimals in round 411, interpreted as exact rationals.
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


def exact_small_graphs():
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
            if (k, m) in pairs:
                check_positive(n, edges, A*k+B*m+C)
                checked += 1
    require([counts[i] for i in range(1, 9)] == [1,2,4,11,34,156,1044,12346], "small graph counts")
    print("线性实验第 411 轮显示式正定检验", checked, "张")
