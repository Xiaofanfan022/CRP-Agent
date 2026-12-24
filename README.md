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
| `python report/replay.py --check-data` | Recomputes nine invariants for 27,810 graphs and replays earlier development runs |

For a new model-backed run, see [configuration, budgets and recovery](crp_agent/agent_v2/README.md). Live requests can incur charges. Keep credentials and run databases local.

## Project materials

- [Course report](report/main.pdf) and [XeLaTeX source](report/main.tex) — problem, workflow, evaluation and proof status.
- [Dataset](crp_agent/data/dataset_all.csv) and [builder](crp_agent/build_dataset.py) — non-isomorphic graphs through order 8 and samples of orders 9–12.
- [Structural holdout](crp_agent/data/holdout_structural.csv.gz) and [generator](crp_agent/agent_v2/holdout.py) — 20,196 records used only at finalization.
- [Midterm report](report/midterm.pdf) and [original agent](crp_agent/agent/) — earlier implementation retained for reference.

## Project structure

Read [the course report](report/main.pdf) for the agent design and [the iteration report](report/iterations.pdf) for the decisions, failures and repairs. The [final slides](report/CRP-Agent-final.pptx) show the original two-stage check (91 passed, then 28 were refuted). The PDFs combine both checks and retain the same 63 candidates.

<details>
<summary>All published files and their roles</summary>

~~~text
CRP-Agent/
├── assets/  # README cover artwork
│   ├── cover.png
│   └── cover.svg
├── crp_agent/  # Agent code, graph data and experiments
│   ├── agent/  # Midterm implementation
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── llm.py
│   │   ├── loop.py
│   │   ├── mock.py
│   │   ├── prompts.py
│   │   └── trace.py
│   ├── agent_v2/  # Final LangGraph implementation
│   │   ├── __init__.py
│   │   ├── audit.py  # Repair analysis and integer checks
│   │   ├── exploration.py  # Form catalogue and batch proposals
│   │   ├── graph.py
│   │   ├── holdout.py  # Builds the structural holdout
│   │   ├── inequalities.py  # State, five nodes, routing and replay
│   │   ├── math_tools.py
│   │   ├── memory.py  # Retrieval and history summaries
│   │   ├── planner.py  # Model requests and decision handling
│   │   ├── README.md
│   │   ├── requirements.txt
│   │   ├── runner.py  # Budgets, checkpoints and exports
│   │   └── test_agent.py  # Unit and integration tests
│   ├── core/  # Shared graph and optimization tools
│   │   ├── __init__.py
│   │   ├── counterexample.py
│   │   ├── features.py
│   │   ├── forms.py  # Fits coefficients by linear programming
│   │   ├── graphgen.py
│   │   ├── informativeness.py
│   │   ├── invariants.py  # Computes nine graph invariants
│   │   ├── split.py
│   │   └── stats.py
│   ├── data/
│   │   ├── dataset_all.csv  # Base table of 27,810 graphs
│   │   ├── dataset_exhaustive.csv
│   │   ├── dataset_meta.json
│   │   ├── dataset_sampled.csv
│   │   └── holdout_structural.csv.gz  # 20,196 structural test records
│   ├── figures/  # Midterm plots
│   │   ├── fig01_invariant_dist.png
│   │   ├── fig02_reed_scatter.png
│   │   ├── fig03_corr_heatmap.png
│   │   ├── fig04_equality_ratio.png
│   │   ├── fig05_sample_graphs.png
│   │   ├── fig06_lp_recovery.png
│   │   ├── fig07_refute_curve.png
│   │   ├── fig08_pvalue_hist.png
│   │   ├── fig09_boundary.png
│   │   ├── fig10_funnel.png
│   │   ├── fig11_agent_funnel.png
│   │   ├── fig12_ablation.png
│   │   ├── fig13_trace_timeline.png
│   │   └── fig14_injection.png
│   ├── viz/  # Plotting code
│   │   ├── __init__.py
│   │   ├── stage1_plots.py
│   │   ├── stage2_plots.py
│   │   ├── stage3_plots.py
│   │   └── style.py
│   ├── __init__.py
│   ├── ablation.py
│   ├── analyze_longrun.py
│   ├── build_dataset.py  # Builds the base dataset
│   ├── ceiling.py
│   ├── config.py
│   ├── fdr_check.py
│   ├── injection.py
│   ├── longrun.py
│   ├── README.md
│   ├── run_baseline.py
│   └── validate_dataset.py
├── report/  # Submission files, sources and evidence
│   ├── evidence/
│   │   ├── afternoon64.json
│   │   ├── inequality_live01.json
│   │   ├── inequality_live02.json
│   │   ├── inequality_live03.json
│   │   ├── inequality_live04.json
│   │   ├── linear1906.json.gz  # Original decisions and observations
│   │   ├── linear_candidates.md  # 63 retained formulas
│   │   ├── linear_holdout_failures.json  # 32 rejected formulas and witnesses
│   │   ├── linear_progress.csv  # Cumulative totals by round
│   │   ├── linear_stats.json  # Aggregated results
│   │   └── linear_witnesses.json  # 28 additional refutations in the historical check
│   ├── figures/  # Workflow diagrams and progress curves
│   │   ├── crp_architecture.pdf
│   │   ├── crp_architecture.png
│   │   ├── crp_architecture.svg
│   │   ├── crp_architecture.tex
│   │   ├── crp_architecture_en.pdf
│   │   ├── crp_architecture_en.png
│   │   ├── crp_architecture_en.svg
│   │   ├── crp_architecture_en.tex
│   │   └── linear_curves.tex
│   ├── sections/  # Midterm report chapters
│   │   ├── 01-problem.tex
│   │   ├── 02-background.tex
│   │   ├── 03-method.tex
│   │   ├── 04-results.tex
│   │   ├── 05-evaluation.tex
│   │   ├── 06-progress.tex
│   │   └── references.tex
│   ├── build.ps1
│   ├── check_afternoon.py
│   ├── CRP-Agent-final.pptx  # Final presentation
│   ├── iterations.pdf  # Run history and iteration results
│   ├── iterations.tex
│   ├── linear_appendices.tex  # Two candidate lists shared by both PDFs
│   ├── linear_results.tex  # Results and discussion
│   ├── linear_review.py  # Rebuilds statistics and replays the linear run
│   ├── main.pdf  # Course report in Chinese
│   ├── main.tex
│   ├── midterm.pdf
│   ├── midterm.tex
│   ├── progress_chart.tex
│   ├── README.md
│   ├── replay.py  # Replays development runs
│   └── target_table.tex
├── scripts/  # Offline workflow and recovery checks
│   ├── check_exploration.py
│   └── check_inequality_run.py
├── .env.example  # Configuration template with no credentials
├── .gitignore
├── crp2.py  # CLI for demos, runs and replay
├── README.md
└── README.zh-CN.md
~~~

</details>
