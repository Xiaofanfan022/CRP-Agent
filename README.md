![CRP-Agent — Discovering inequalities between graph invariants](assets/cover.png)

**English** · [简体中文](README.zh-CN.md)　|　[Course report · 中文 PDF](report/main.pdf) · [Iteration report](report/iterations.pdf) · [Final slides](report/CRP-Agent-final.pptx) · [Candidate index](report/evidence/linear_candidates.md) · [Reproduction guide](report/README.md)

# CRP-Agent

Can a mathematical agent learn from a graph that breaks its conjecture? CRP-Agent searches for linear bounds between nine graph invariants. A language model chooses variables and signs, a linear program fits coefficients, and graph algorithms look for counterexamples. Each decision and its outcome are recorded so the search can be replayed offline.

## A repair in two rounds

In round 2, the agent proposed bounding the number of edges $m$ using the independence number $\alpha$ and matching number $\nu$. The fitted inequality held on all 13,598 discovery graphs.

$$m \leq -2\alpha + 3\nu + 19$$

On the star $K_{1,8}$, the right-hand side is 6, but the graph has 8 edges. The agent added the number of vertices $n$ in round 3. The revised bound passed the star and failed on $K_{2,8}$.

| Test graph | Edges | Round 2 upper bound | Round 3 upper bound |
| --- | ---: | ---: | ---: |
| $K_{1,8}$ | 8 | 6 | 10.86 |
| $K_{2,8}$ | 16 | 9 | 15.71 |

This is why the verifier tests both stored counterexamples and fresh graphs after a repair. [The iteration report, page 2](report/iterations.pdf#page=2) gives the exact values.

## How the agent works

![Dataset construction, LangGraph nodes and feedback paths](report/figures/crp_architecture_en.png)

1. **Propose.** The [planner](crp_agent/agent_v2/planner.py) receives recent observations and a [summary of past evidence](crp_agent/agent_v2/memory.py). After a refutation it may revise the bound while keeping the same target and direction.
2. **Fit.** The [solver](crp_agent/core/forms.py) minimizes average slack. Duplicate forms, equivalent formulas and bounds dominated on the discovery set skip testing.
3. **Check.** [Graph tools](crp_agent/core/invariants.py) evaluate the formula against stored witnesses, constructed graphs and a validation sample.
4. **Review.** The [LangGraph workflow](crp_agent/agent_v2/inequalities.py) records the decision and updates memory. After two rounds without a testable formula, the [exploration policy](crp_agent/agent_v2/exploration.py) searches underexplored forms in batches.
5. **Finalize.** At the end of the run, the verifier checks pending formulas on 24,129 records (3,933 sampled graphs of order 12 and 20,196 constructions of orders 9–24).

## Linear experiment

The recorded run used DeepSeek-V4.1-Flash for 873 decisions and local rules for 1,033 batches. The agent covered **10,368 signed forms in 1,906 rounds**. Of 456 formulas tested, 361 were refuted during exploration. Stored witnesses accounted for 332 of these refutations. The structural families were chosen after the first run. Rechecking all 95 pending formulas rejected 32 (4 original and 28 additional), leaving **63 candidates**. This was a retrospective check.

| Proof status of the 63 retained candidates | Count |
| --- | ---: |
| Exact statements derived from the candidates and proved after the run | 32 |
| Unresolved in this project | 31 |

The appendices list statements by proof status, assessed after the search. Some statements imply others or recover known bounds. **No claim of mathematical novelty is made.** These counts exclude the optional quadratic mode.

[Recorded decisions](report/evidence/linear1906.json.gz) · [Round-by-round counts](report/evidence/linear_progress.csv) · [Counterexamples](report/evidence/linear_holdout_failures.json) · [Statistics](report/evidence/linear_stats.json)

## Run offline

Use Python 3.12 in a fresh virtual environment. From the repository root, run the following commands. No API key is required.

~~~sh
python -m pip install -r crp_agent/agent_v2/requirements.txt
python crp2.py demo first_demo --steps 6
python crp2.py verify first_demo
~~~

The demo uses scripted actions. Open `crp_agent/runs/v2/first_demo/summary.md` to inspect the six rounds. Choose a new run name for each demo.

| Command | What it checks |
| --- | --- |
| `python crp2.py test` | Unit and integration tests |
| `python report/linear_review.py` | Rebuilds the statistics, rechecks the expanded holdout and checks the finite computation for round 411 |
| `python report/linear_review.py --replay` | Also reruns all 1,906 rounds using recorded decisions. This is the slowest check. |

For a new model-backed run, see [configuration, budgets and recovery](crp_agent/agent_v2/README.md). Live requests can incur charges. Keep credentials and run databases local.

## Project structure

Start with [the five LangGraph nodes](crp_agent/agent_v2/inequalities.py) to follow a decision from proposal to verification. For a worked example, see [the iteration report](report/iterations.pdf#page=2).

~~~text
CRP-Agent/
├── crp2.py                  # Command-line entry point
├── crp_agent/
│   ├── agent_v2/            # Workflow, memory, exploration and checkpoints
│   ├── core/                # Graph invariants, linear programming and screening
│   └── data/                # Base graphs and structural holdout
├── report/
│   ├── main.pdf             # Course report
│   ├── iterations.pdf       # Run history and candidate lists
│   ├── CRP-Agent-final.pptx # Final slides
│   ├── evidence/            # Decisions, statistics, candidates and counterexamples
│   └── figures/             # Workflow diagrams and progress curves
├── scripts/                 # Offline exploration and recovery tests
└── assets/                  # Project cover
~~~

The slides show the two checks separately. Of the 91 initial survivors, 28 failed the structural tests. The reports combine both checks and list the same 63 candidates.
