"""Aggregate evidence and check simple rational reconstructions using integer arithmetic."""
from collections import Counter
from fractions import Fraction
from math import lcm
from .exploration import feature


def integer_check(eq, tables):
    """Check a nearby rational formula, never silently replace the floating LP result."""
    weights = {**eq["coef"], "constant": eq["b"]}
    if eq["target"] == "rho" or any(v != 0 and "rho" in k.split("*") for k,v in weights.items()):
        return {"status": "spectral"}
    fractions = {k: Fraction(v).limit_denominator(12) for k,v in weights.items()}
    if any(abs(float(q)-weights[k]) > 1e-9 for k,q in fractions.items()):
        return {"status": "no_simple_fraction"}
    scale = lcm(*(q.denominator for q in fractions.values()))
    terms = {k: int(q*scale) for k,q in fractions.items() if q}
    constant = terms.pop("constant", 0)
    stages = {}
    for name, df in zip(("discovery", "validation", "holdout"), tables, strict=True):
        # Integer columns of the supplied graph table are exact, with n <= 12.
        diff = constant - scale * df[eq["target"]].to_numpy(dtype="int64")
        for k, v in terms.items():
            diff += v * feature(df,k).to_numpy(dtype="int64")
        if eq["direction"] == "ge":
            diff = -diff
        stages[name] = {"count": len(df), "minimum": int(diff.min()),
                        "violations": int((diff < 0).sum()), "tight": int((diff == 0).sum())}
    return {"status": "violated" if any(s["violations"] for s in stages.values()) else "checked",
            "scale": scale, "target": eq["target"], "direction": eq["direction"],
            "rhs": terms, "constant": constant, "stages": stages}


def analyze(items, tables, evaluate):
    """Re-evaluate a revised formula on the precise graph it was intended to address."""
    by_step = {e["step"]: e["outcome"] for e in items}
    repairs, checks = [], {}
    for e in items:
        out = e["outcome"]
        previous = by_step.get(e.get("parent"), {})
        if previous.get("kind") == "refuted" and "eq" in out:
            w = previous["counterexample"]
            lhs, rhs, gap = evaluate(out["eq"], w["inv"])
            repairs.append({"parent":e["parent"], "step":e["step"], "lhs":lhs, "rhs":rhs,
                            "previous_violation":w["violation"], "new_violation":gap})
        if out["kind"] == "survived":
            checks[str(e["step"])] = integer_check(out["eq"], tables)
    return {"rounds":len(items), "outcomes":dict(Counter(e["status"] for e in items)),
            "repairs":repairs, "integer_checks":checks}
