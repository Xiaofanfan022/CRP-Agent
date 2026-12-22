"""Bounded, evidence-only context derived from the current run's event ledger."""
from collections import Counter
from itertools import combinations
import json

from ..config import INVARIANTS
from ..core.forms import Form


def research_memory(db, step):
    """Never feed the model earlier model commentary, raw edges or final audit data."""
    attempts, outcomes = Counter(), Counter()
    pending, refuted = [], {}
    for (raw,) in db.execute("SELECT data FROM events WHERE step < ? ORDER BY step", (step,)):
        event = json.loads(raw)
        result = event["outcome"]
        kind = result["kind"]
        if kind in ("holdout_failed", "survived") or "holdout" in result:
            raise RuntimeError("该运行已接触留出集，禁止继续规划")
        outcomes[kind] += 1
        if "form" not in result:
            continue
        eq = result["eq"]
        target = eq["target"]
        attempts[target] += 1
        entry = {"round": event["step"], "formula": result["formula"]}
        if kind == "pending":
            pending.append({**entry, "validation_tight": result["validation"]["tight"]})
        if kind == "refuted":
            w = result["counterexample"]
            refuted[target] = {**entry, "inv": w["inv"], "violation": w["violation"]}
    return {
        "evaluated_by_target": {t: attempts[t] for t in INVARIANTS},
        "outcomes": dict(outcomes),
        "pending_examples": pending[:1] + pending[1:][-2:],
        "refuted_examples": sorted(refuted.values(), key=lambda e: -e["round"])[:3],
    }


def fresh_forms(coverage, tried, corr, avoid=()):
    """One unseen two-term template per low-coverage target, up to four in total."""
    tried = set(tried)
    proposals = []
    targets = sorted(INVARIANTS, key=lambda t: (t in avoid, coverage[t]))
    for t in targets:
        other = sorted((p for p in INVARIANTS if p != t), key=lambda p: -abs(corr.at[t,p]))
        for pair in combinations(other, 2):
            ps = tuple(sorted(pair))
            signs = tuple(1 if corr.at[t,p] >= 0 else -1 for p in ps)
            choices = [Form(t, ps, signs, d) for d in ("le", "ge")]
            available = next((form for form in choices if form.key not in tried), None)
            if available is not None:
                proposals.append(available)
                break
        if len(proposals) == 4:
            break
    return proposals
