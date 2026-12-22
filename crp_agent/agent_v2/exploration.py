"""Opt-in, deterministic coverage of the finite signed affine form space."""
from collections import Counter
from functools import lru_cache
from itertools import combinations, combinations_with_replacement, product
import random

import networkx as nx

from ..config import INVARIANTS
from ..core.forms import Form

BATCH = 12
POLICY = "coverage-v1"
PRODUCTS = tuple(f"{x}*{y}" for x, y in combinations_with_replacement(sorted(INVARIANTS), 2))


def feature(data, name):
    """Same product convention for a graph, a table and a stored counterexample."""
    if "*" not in name:
        return data[name]
    x, y = name.split("*")
    return data[x] * data[y]


def product_forms(target, direction, others):
    # A single quadratic monomial (including a square), 0..2 linear terms.
    for x, y in combinations_with_replacement(others, 2):
        for n in range(3):
            for linear in combinations(others, n):
                terms = tuple(sorted((*linear, f"{x}*{y}")))
                for signs in product((-1, 1), repeat=len(terms)):
                    yield Form(target, terms, signs, direction)


@lru_cache(maxsize=3)
def catalogue(quadratic=False):
    """The same 18 buckets and ordering are used in execution and replay."""
    rng = random.Random(20261221)
    buckets = {}
    for target in INVARIANTS:
        others = sorted(v for v in INVARIANTS if v != target)
        for direction in ("le", "ge"):
            pool = list(product_forms(target, direction, others)) if quadratic else [
                    Form(target, terms, signs, direction)
                    for n in (1, 2, 3)
                    for terms in combinations(others, n)
                    for signs in product((-1, 1), repeat=n)]
            rng.shuffle(pool)
            # Mixed signs explore corrections. Defer all-negative templates,
            # which often reduce to a constant on the discovery sample.
            pool.sort(key=lambda f: all(s == -1 for s in f.signs))
            buckets[target, direction] = tuple((f.key, f) for f in pool)
    return buckets


def size(quadratic=False):
    return sum(len(pool) for pool in catalogue(quadratic).values())


def choices(forms, step, count=BATCH, *, quadratic=False):
    """Draw round-robin across least tried target/direction pairs, including rejected fits."""
    tried = set(forms)
    coverage = Counter(tuple(key.split(" ", 2)[:2]) for key in tried)
    buckets = catalogue(quadratic)
    order = list(buckets)
    start = step % len(order)
    order = sorted(order[start:] + order[:start], key=lambda k: coverage[k])
    pools = [iter(buckets[k]) for k in order]
    while pools and count:
        active = []
        for pool in pools:
            for key, form in pool:
                if key not in tried:
                    yield form
                    count -= 1
                    if not count:
                        return
                    active.append(pool)
                    break
        pools = active


def proposal(form, stalled):
    strategy = {"chi":"color", "omega":"color", "alpha":"sparse", "nu":"sparse",
                "m":"dense", "rho":"dense"}.get(form.target, "random")
    return dict(action="propose", origin="rule", policy=POLICY,
                args=dict(target=form.target, direction=form.direction,
                          predictors=list(form.predictors), signs=list(form.signs),
                          strategy=strategy),
                feedback=f"已连续 {stalled} 轮未得到可检验的新公式",
                reason="优先覆盖尝试次数较少的目标和方向，跳过全部已试形式",
                expected="本地拟合后，检验首个未被筛除的数值关系")


def additional_graphs():
    """Disjoint components challenge scaling assumptions. Exclude order 12."""
    for component, copies in ((nx.complete_graph(4), 4), (nx.complete_graph(3), 5),
                              (nx.cycle_graph(5), 3), (nx.complete_graph(2), 8),
                              (nx.complete_graph(5), 3)):
        yield nx.disjoint_union_all([component] * copies)
