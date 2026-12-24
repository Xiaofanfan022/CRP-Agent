"""Structural holdout. Rebuild with python -m crp_agent.agent_v2.holdout."""
import csv
import gzip
import networkx as nx
from ..config import DATA_DIR
from ..core.invariants import compute_all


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


def build():
    path = DATA_DIR / "holdout_structural.csv.gz"
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, "graph_id source n m Delta delta alpha omega chi nu rho edges".split())
        writer.writeheader()
        for i, (family, _, g) in enumerate(family_graphs(), 1):
            edges = list(g.edges())
            writer.writerow(dict(compute_all(len(g), edges), graph_id=f"s{i:05d}",
                                 source=family, edges=";".join(f"{u}-{v}" for u,v in edges)))
    if i != 20196:
        raise ValueError(i)
    tmp.replace(path)


if __name__ == "__main__":
    build()
