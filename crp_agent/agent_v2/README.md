# Running CRP-Agent

[English overview](../../README.md) · [中文介绍](../../README.zh-CN.md) · [Offline verification](../../report/README.md)

Use Python 3.12 from the repository root. Install the dependencies with `python -m pip install -r crp_agent/agent_v2/requirements.txt`. For an offline run, use `python crp2.py demo first_demo --steps 6`. No credentials are needed for the demo or for replay.

## Live requests

Copy [the example configuration](../../.env.example) to `.env` at the repository root. Set `OPENAI_BASE_URL` to the HTTPS base URL of a compatible chat completions API, `OPENAI_API_KEY` to a private key, and `MODEL_NAME` to the provider's exact model ID. The planner expects JSON output. The optional `doctor` command checks model listing only. A provider can support chat without providing that endpoint.

The following example sends **billable** requests. Set a new name and choose limits appropriate for your provider.

~~~sh
python crp2.py doctor
python crp2.py run example01 --explore --steps 20 --calls 20 --tokens 200000 --hours 1
~~~

The model proposes signed forms or repairs a refuted bound. The local policy takes over after two rounds without a testable formula. It tries up to 12 forms per batch and sends at most one to the verifier. The optional `--quadratic` mode changes the search space and was excluded from the reported linear results.

## Inspect, pause or finalize

Each command below is a separate operation. Use the same run name. A stop request is checked before the next planning step. Wait for the active process to pause before resuming or finalizing.

| Command | Effect |
| --- | --- |
| `python crp2.py report example01` | Print the saved summary |
| `python crp2.py stop example01` | Ask the running process to pause |
| `python crp2.py resume example01 --hours 1` | Continue from a checkpoint, potentially making more paid requests |
| `python crp2.py finish example01` | End a paused search and evaluate the holdout set |
| `python crp2.py verify example01` | Replay saved decisions offline |

Time limits apply per invocation. Request and token budgets are cumulative. The token limit uses a conservative reservation before each call and is a soft limit. If a request was interrupted, check provider usage before considering `--ack-uncertain`. Resending the request may incur a second charge.

Reaching the step limit or exhausting the form space triggers final evaluation. A finalized run cannot resume. Keep the complete directory under `crp_agent/runs/v2/` private. SQLite files, request payloads, raw responses and traces are local working data. Only reviewed evidence is distributed in [report/evidence](../../report/evidence/).

## Holdout versions

New runs evaluate 3,933 sampled graphs and 20,196 structural records together during finalization. Archived runs without the expanded holdout flag keep the original 3,933-record check. To review the full linear experiment with the expanded table, run `python report/linear_review.py --replay` from the repository root. This leaves the archived decisions intact.
