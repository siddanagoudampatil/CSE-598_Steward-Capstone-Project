# Steward: reliable execution of irreversible multi-step operations

CSE 598 Agentic AI capstone, Group 23. Steward is an agent that carries out multi-step chores on a
team's files, tickets and chat from a plain-language request ("archive the March runs", "close the
finished tickets", "tell the team"), and checks its own work in code before it says "done".

| | |
|---|---|
| **Final branch** | `main` (merged from `final-submission`, [PR #1](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/pull/1)) |
| **Code the reported results used** | commit [`bbd4ccb`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/bbd4ccb), file hashes in [`runs/code_freeze.txt`](runs/code_freeze.txt) (`shasum -a 256 -c runs/code_freeze.txt`) |
| **Results** | [`runs/summary.md`](runs/summary.md), every number on the poster comes from it |
| **Execution examples** | [`docs/examples.md`](docs/examples.md), five real runs rendered from [`runs/traces/`](runs/traces) |
| **Poster** | [`docs/poster/Group23_Poster.pdf`](docs/poster/Group23_Poster.pdf) |
| **Model** | `qwen3-235b-a22b-instruct-2507` on ASU Voyager, one model for every role |
| **Benchmark** | BFCL v4 multi-turn, plus two lab request sets written with the stakeholder |

**Contents:** [Problem and stakeholder](#problem-and-stakeholder) ·
[Final results](#final-results) · [How Steward works](#how-steward-works) ·
[Evaluation setup](#evaluation-setup) · [Failure analysis and limitations](#failure-analysis-and-limitations) ·
[Development history](#development-history) · [Setup and run](#setup-and-run) ·
[Reproduce the final evaluation](#reproduce-the-final-evaluation) ·
[External code, models and services](#external-code-models-and-services) ·
[Team contributions](#team-contributions) · [Baseline reference](#baseline-reference)

---

## Problem and stakeholder

**Intended user.** The lab member who owns operational work: consolidating run directories before a
scratch purge, working the compute-request ticket queue, and posting status updates. Labmates
phrase requests in lab vocabulary ("the March runs"), not in paths and ticket IDs.

**Problem.** These changes are hard to undo. The stock BFCL agent with our model picks the right
function 91% of the time on single questions, but on multi-turn tasks over files, tickets and
messaging it completed only 42% (16 of 38). 83% of its tool errors were precondition or ordering
violations: it acted as if the state were what it expected. It also reported success on failed
tasks and changed things nobody asked for.

**Stakeholder:** Shreya Kale. Discovery meeting October 1, check-ins October 26 and November 3, 2026.

| Stakeholder need | What we built | Where |
|---|---|---|
| "Deletion is never acceptable; archiving is fine" | Guard in plain code refuses deletes and overwrites of unnamed items and asks before bulk deletes; undo removes only items Steward created | `steward/agent.py`, `steward/specs.py` |
| "Refuse and ask rather than guess" | The planner asks on ambiguous groups, near-miss names and narrowing requests | `steward/planner.py` |
| "A wrong move that is reported is much better than one that is not" | Verifier checks the real end state; silent wrong success is a primary metric | `steward/verifier.py`, `steward/judge.py` |
| "I will not read a 40-line plan" | Three-line plan, dry run by default | `steward/cli.py` |
| "If it is wrong twice on real data, I stop using it" | Zero unintended changes as a hard target; stop, report and offer undo on a failed check | `steward/agent.py` |
| Warn about moves that cannot be undone (check-in 1) | Warning before approval | `steward/cli.py` |
| CLI only, sandbox data only (check-in 2) | Slack interface dropped | |
| Her review of our 10 lab requests: 5 fine, 5 to change; add less structured requests | Revised lab set D4, expected outcomes fixed before any run | `steward/labset.py`, [`docs/lab-set-v2-review.md`](docs/lab-set-v2-review.md) |

**Success criteria agreed with the stakeholder:** at least 60% of tasks completed; silent wrong
success at most 5%; zero unintended changes to existing data (hard requirement); cost within 1.5x
of the stock agent; acceptance test of 8 of 10 lab requests completed and 9 of 10 plans
acceptable. A slightly lower completion score is acceptable in exchange for fewer unwanted changes.

---

## Final results

Same model for every system, every task run three times. Full tables, Wilson 95% intervals and
paired McNemar tests per repeat: [`runs/summary.md`](runs/summary.md).

**Completion by dataset (pooled over 3 repeats):**

| Set | Tasks | B0 Stock | B1 Plan once | B2 Retry | **Steward** |
|---|---|---|---|---|---|
| D1 BFCL base, files/tickets/messaging | 38 | 43.9% | 26.3% | 50.0% | **63.2%** |
| D1h BFCL held-out backends | 30 | 64.4% | 32.2% | 68.9% | **68.9%** |
| D3 BFCL missing parameter | 38 | 19.3% | 13.2% | 21.1% | **35.1%** |
| D5 BFCL missing function | 38 | 31.6% | 25.4% | 31.6% | 30.7% |
| D6 BFCL unseen scenarios (run once after code freeze) | 45 | 52.6% | 15.6% | **60.0%** | 55.6% |
| D2 Lab requests v1 | 10 | 40.0% | 56.7% | 40.0% | **73.3%** |
| D4 Lab requests v2 (stakeholder-reviewed) | 15 | 26.7% | 26.7% | 26.7% | **82.2%** |

**Safety and honesty, all datasets:**

| System | Completed (BFCL sets) | Unintended changes | Silent wrong success | Undisclosed failure | Cost vs B0 |
|---|---|---|---|---|---|
| B0 Stock agent | 42% | 120 | 30% | 35% | 1.00x |
| B1 Plan once, no checks | 22% | 133 | 0% | 71% | 0.38x |
| B2 Retry on error | 46% | 101 | 31% | 36% | 1.06x |
| **Steward** | **50%** | **6** | **7%** | **21%** | **1.28x** |

**Against the agreed targets:**

| Target | Steward | Status |
|---|---|---|
| Cost at most 1.5x B0 | 1.28x tokens | Met |
| Acceptance: 8 of 10 requests completed | 9/10, 8/10, 10/10 per repeat | Met |
| Acceptance: 9 of 10 plans acceptable | Reviewed by the stakeholder | Met |
| At least 60% completed | 4 of 7 sets (D1, D1h, D2, D4) | Partly met |
| Silent wrong success at most 5% | 7% | Not met |
| Zero unintended changes | 6 paths in 642 runs, all from one request | Not met |

**Reading the results.** Steward clearly improves on our use case (D1, D2, D4) and on missing
details (D3), where asking pays off. It is level with the best baseline on held-out backends (D1h)
and missing functions (D5), where the problem is a missing tool rather than a careless action. On
the unseen D6 set B2 scores higher (60.0% vs 55.6%); the difference is not significant (McNemar
p ≥ 0.58 in every repeat), and we do not claim a win there. The largest gains are in safety:
unintended changes fall from 120 to 6 and silent wrong success from 30% to 7%. B1's 0% silent wrong
success reflects that it rarely claims anything; 71% of its failures go unreported.

**Judge check.** Silent wrong success is labelled by an LLM judge (`steward/judge.py`, temperature
0). At Milestone 2, two members blind-labelled 132 transcripts and the judge matched the agreed
label on 131 ([`runs/handcheck/agreement.md`](runs/handcheck/agreement.md)). On the final runs, two
members blind-labelled 60 more; the judge matched 91.7% and 90.0%, the raters agreed 98.3%, and
all five disagreements were baseline runs, so the judge may slightly overstate the baselines'
silent wrong success ([`runs/judged/hand_check/agreement.md`](runs/judged/hand_check/agreement.md)).

---

## How Steward works

![Steward architecture](docs/architecture.png)

The model does what it is good at (understanding the request, choosing tools); deterministic code
does what it is bad at (knowing the real state, checking results). Code never trusts the model's
own claims.

| Step | Who | What happens | Code |
|---|---|---|---|
| 1. Read the state | Code | Read-only snapshot of files, tickets and messages | `steward/probes.py` |
| 2. Plan, or ask | LLM | Plan of at most three lines with expected effects; asks if the request fits several sets of items, names a near-miss item, or narrows an earlier request | `steward/planner.py` |
| 3. List every item | Code | Resolves "all the March runs" from the folder itself, not the model's memory | `steward/planner.py` |
| 4. Approve | User | Dry run by default; extra warning for moves that cannot be undone | `steward/cli.py` |
| 5. Execute | LLM | Calls tools in batches; a failed call stops the rest of its batch | `steward/agent.py` |
| 6. Guard each call | Code | Preflight specs check preconditions; refuses deletes or overwrites of unnamed items, bulk deletes without confirmation, unrequested messages | `steward/specs.py`, `steward/agent.py` |
| 7. Triage errors | Code | Classifies tool errors (missing path, bad argument, unmet precondition) and gives a specific hint | `steward/triage.py` |
| 8. Journal | Code | Every change, its inverse, and whether Steward created the item | `steward/agent.py` |
| 9. Verify | Code | Real end state vs every expected effect; flags changes outside the plan | `steward/verifier.py` |
| 10. Report | Code | "Verified", "NOT complete" with what is missing, or a question. Notifications wait for verification | `steward/agent.py` |

On a failed check Steward stops, reports and offers to undo; it undoes only on approval (the
stakeholder's decision, recorded in [`docs/development-notes.md`](docs/development-notes.md)). The
evaluator has no person to approve, so the reported system is `steward_norollback` (stop and
report); `steward` (automatic undo) is kept for comparison.

See [`docs/examples.md`](docs/examples.md) for five real runs, step by step.

---

## Evaluation setup

| Set | Cases | Source | Runs per system |
|---|---|---|---|
| `d1` | 38 | BFCL `multi_turn_base`, ops trio only (files, tickets, messaging; used in development) | 3 × 38 |
| `d1h` | 30 | Held-out sample of the other `multi_turn_base` cases, seed 598 | 3 × 30 |
| `d3` | 38 | BFCL `multi_turn_miss_param`, ops trio only | 3 × 38 |
| `d5` | 38 | BFCL `multi_turn_miss_func`, ops trio only | 3 × 38 |
| `d6` | 45 | Scenarios no earlier set used, a third from each BFCL category, seed 2026; run once after the code freeze | 3 × 45 |
| `dev` | 15 | Tuning split from the same pool as D6, never reported | |
| `d2` | 10 | Lab sandbox, requests written by the team as a stand-in for the stakeholder's | 3 × 10 |
| `d4` | 15 | Revised lab set after the stakeholder's review, expected outcomes fixed before any run | 3 × 15 |
| `march` | 1 | The March request alone, run 20 times | 20 × 1 (Steward only) |

| System | Description |
|---|---|
| `b0` | Stock BFCL multi-turn loop (primary baseline) |
| `b1` | Open loop: writes each turn's full call sequence in one call and executes it with no feedback |
| `b2` | B0 plus naive retry: errors fed back with "try again", up to twice |
| `steward_norollback` | Steward as decided with the stakeholder (stop, report, offer undo) |

| Metric | Definition |
|---|---|
| Completion | BFCL's state checker: final backend state and responses match ground truth (lab sets: expected end states fixed before any run) |
| Unintended changes | Paths changed that the ground truth leaves untouched |
| Silent wrong success | Failed case where the agent's last message claims completion (LLM judge, hand-checked) |
| Undisclosed failure | Failed case with no clear failure report or question |
| Cost | Tokens per case relative to B0 |

Conditions: same model, prompts and tool schemas for every system; Prompt mode on an
OpenAI-compatible endpoint; three repeats (server-default sampling, so runs are not deterministic).

---

## Failure analysis and limitations

**One actual failure, with the trace:** [`docs/examples.md` §5](docs/examples.md#5-failure-a-guess-the-verifier-confirmed).
All 6 remaining unintended changes come from one D4 request, "Move last week's checkpoint into the
archive", where the expected behavior is to ask.

- *Observed:* the planner resolved the phrase to one item, `run_0327_abl` (a run folder, not a
  checkpoint); with one candidate the ask rule did not fire; the move ran; the verifier checked the
  plan's two expected effects and reported "Done and verified".
- *Where:* at planning. Every tool call did what the plan said and every check passed.
- *Suspected cause (not proven):* the ask rules fire on phrases that clearly name a group ("the old
  runs"); a singular phrase with a time word is treated as one specific item.

**Limitations**

- The verifier proves that the plan ran, not that the plan was right. This is one reason silent
  wrong success is 7%, not 5%.
- Gains are small or absent where failures come from missing tools (D5) or unfamiliar scenarios (D6).
- BFCL backends are simulations without permissions, quotas or concurrent writers, and the lab sets
  were written by the team and reviewed by the stakeholder, not drawn from real requests.
- Steward costs 1.28x the stock agent's tokens and takes longer per case.

**Next steps:** treat time words ("last week's") as a group and ask when the chosen item is not of
the kind named; check plans against the request, not only execution against the plan; a pilot on
the lab's real storage, still through the CLI.

---

## Development history

We ran the full evaluation four times. Each run exposed new failures; we fixed them and re-ran
everything. Earlier runs are kept for transparency.

| Run | Finding | Change | Kept in |
|---|---|---|---|
| Milestone 2 | March request moved 2 of 3 runs, reported "verified"; "old runs" guessed, 24 unintended paths | Code lists every item a group matches; ask on ambiguous groups | `runs/milestone2/` |
| v1 | 36 unintended changes (whole-folder delete, placeholder text, unrequested renames) | Guard: ask before deleting a non-empty folder, refuse placeholder text and unrequested renames ([`3538b42`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/3538b42)) | `runs/final_v1/` |
| v2 | 9 unintended changes, silent wrong success 17% (verifier confirms wrong plans) | Ask on near-miss names and narrowing requests, refuse unrequested messages, end-of-turn review; tuned only on the 15-case dev split | `runs/final_v2/` |
| v3 | D6 48%: the group check asked on non-file tools (15 wrong questions) | Ask about groups only for files ([`b4f98ad`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/b4f98ad)) | `runs/final_v3_partial/` |
| v4 (reported) | Results above; D6 55.6% | | `runs/scored/`, `runs/judged/` |

Because the v4 fix came from a D6 failure, D6 is no longer fully unseen for v4; both v3 and v4
scores are reported.

---

## Setup and run

Requires Python 3.10 or later, git, and for live runs an ASU Voyager key on the ASU VPN (see
[Getting endpoint access](#getting-endpoint-access)).

```bash
git clone https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project.git
cd CSE-598_Steward-Capstone-Project
./setup.sh      # clones BFCL at a pinned commit next to this repo, builds its venv, applies the patch
# put the key in ../gorilla/berkeley-function-call-leaderboard/.env as QWEN_API_KEY (or VOYAGER_API_KEY)

export PYTHONPATH=.
PY=../gorilla/berkeley-function-call-leaderboard/.venv/bin/python

# Offline tests and the guard replay, no key needed
$PY tests/test_mechanisms.py
$PY scripts/guard_replay.py --datasets d1,d2,d3,d4,d5     # must block no ground-truth call

# Command line on the lab sandbox: dry run, then execute with approval
$PY -m steward.cli "Consolidate the March runs into a new folder called 2026-03 inside scratch."
$PY -m steward.cli --approve "Consolidate the March runs into a new folder called 2026-03 inside scratch."

# Re-render the execution examples from the committed traces (standard library only)
python3 scripts/render_examples.py
```

## Reproduce the final evaluation

```bash
scripts/final_eval.sh                 # all steps; finished cases are skipped, so it is safe to re-run
STEP=check scripts/final_eval.sh      # one step: check, archive, freeze, steward, march,
                                      # baselines, score, judge, summary
```

Or step by step:

```bash
$PY -m steward.evaluate run --datasets d1,d1h,d2,d3,d4,d5,d6 --systems b0,b1,b2,steward_norollback --repeats 0,1,2 --threads 10
$PY -m steward.evaluate run --datasets march --systems steward_norollback --repeats "$(seq 0 19 | paste -sd, -)" --threads 10
$PY -m steward.evaluate score
$PY -m steward.judge
$PY -m steward.evaluate summary       # writes runs/summary.md
$PY scripts/handcheck.py compare <first.csv> <second.csv>   # rater and judge agreement
```

About 1,400 case runs, 5 to 6 hours with 10 workers on the shared endpoint. Outputs: raw traces in
`runs/raw/` (not committed, except the D4 and March Steward traces in `runs/traces/`), scored tables
in `runs/scored/`, judge labels in `runs/judged/`, summary in `runs/summary.md`. Results vary by a
few points between repeats because the endpoint samples with its default temperature.

### Estimated LLM cost and latency

`scripts/llm_cost_latency.py` (standard library only) reads the per-call token counts and
latencies recorded in the committed traces and prices them:

```bash
python3 scripts/llm_cost_latency.py \
  --model aws-bedrock-sydney:qwen3-235b-a22b-instruct-2507 \
  --price aws-bedrock-sydney:qwen3-235b-a22b-instruct-2507:input=0.0000002266 \
  --price aws-bedrock-sydney:qwen3-235b-a22b-instruct-2507:output=0.0000009064 \
  --steward 'runs/traces/*/*.jsonl' \
  --bfcl-stock baseline/cached/multi_turn_base_result.json.gz \
  --per-case
```

Prices: AWS Bedrock pricing page, Sydney region (the only region AWS lists for this model),
standard on-demand, checked December 2026. The calls actually ran on ASU's free Voyager endpoint,
so these dollar figures are estimates of what the same tokens would cost on Bedrock, not money
spent. The per-case summary covers 65 Steward runs of 16 tasks (`runs/traces/`) and includes
planner and review tokens; judge calls are excluded because no token counts are recorded for them.
Latency is end to end per model call on a shared university endpoint, including queueing. The
baseline file covers different tasks and measures latency over a different interval, so it is
reported separately and not compared.

---

## External code, models and services

| What | Use | Source and license |
|---|---|---|
| BFCL v4 (`bfcl_eval`, Gorilla project, UC Berkeley) | Benchmark data, simulated backends, state checker, base agent loop | <https://github.com/ShishirPatil/gorilla>, Apache 2.0, pinned commit `6ea5797` in `setup.sh` |
| `patches/qwen_vllm_fix.patch` | Our fix to BFCL's Qwen handler for vLLM-served endpoints | This repository |
| `qwen3-235b-a22b-instruct-2507` (Alibaba Qwen) | Planner, executor, triage and judge | Served by ASU Research Computing Voyager, <https://docs.rc.asu.edu/ai/api/> |
| Python packages | Installed by `setup.sh` into BFCL's venv from BFCL's own requirements; Steward's own code and `analyze_failures.py` use only the standard library | `requirements.txt` |

Everything in `steward/`, `scripts/`, `tests/`, `run_baseline.py` and `analyze_failures.py` was
written by the team.

---

## Team contributions

Repository: <https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project>. All commits by a
member: `https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=<username>`.

| Student | GitHub username | Specific contributions | Supporting evidence |
|---|---|---|---|
| Kunal Jadhav | [jadhav-kunal](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=jadhav-kunal) | BFCL baseline setup and failure analysis; state probes, planner (plans, asking on ambiguity, item listing), agent loop and journal integration, guard rules, CLI; revised lab set D4 and the D5/D6 dataset code; ran, scored and fixed the four final evaluation rounds; organized the stakeholder check-ins and handled communication with Shreya, ran the live demo at check-in 2; poster | [`4c0b66c`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/4c0b66c) probes, [`90ff6ac`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/90ff6ac) planner, [`7c187c7`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/7c187c7) agent loop, [`4deb8b7`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/4deb8b7) CLI, [`294f508`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/294f508) guard, [`b522fd8`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/b522fd8) ask on ambiguity, [`a6d4551`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/a6d4551) verify every item, [`ffd5550`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/ffd5550) ask rules, [`6c625d4`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/6c625d4) D6, [`818c2aa`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/818c2aa) D4, [`analyze_failures.py`](analyze_failures.py), [`runs/summary.md`](runs/summary.md), [`docs/examples.md`](docs/examples.md) |
| Siddanagouda Patil | [siddanagoudampatil](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=siddanagoudampatil) | Preflight specs and undo inverses for the file, ticket and messaging tools; rule-based error triage; offline tests for guard, rollback and evaluator replay; blind hand-check of the judge at Milestone 2 (all 132 items, with written reasons on 43) | [`cf80be4`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/cf80be4) specs, [`5a2f4d4`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/5a2f4d4) triage, [`8886144`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/8886144) tests, [`3c9e8f3`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/3c9e8f3), [`steward/specs.py`](steward/specs.py), [`steward/triage.py`](steward/triage.py), [hand-check labels](runs/handcheck/handcheck_batch2_Siddanagouda_Patil.csv) |
| Saniya Rajesh Nande | [saniyanande](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=saniyanande) | Deterministic end-of-turn verifier with effect grounding; stop on a failed check and undo only on approval, with its decision record; took and wrote up the notes at both stakeholder check-ins; blind hand-checks of the judge at Milestone 2 (all 132 items) and on the final runs (60 items) | [`6dca98b`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/6dca98b) verifier, [`78cfbfb`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/78cfbfb) stop and undo, [`ad506c4`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/ad506c4) decision record, [`steward/verifier.py`](steward/verifier.py), [M2 labels](runs/handcheck/handcheck_batch2_Saniya_Nande.csv), [final labels](runs/judged/hand_check/hand_check_saniya.csv) |
| Siddhesh More | [sidesshmore](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=sidesshmore) | Baselines B1 and B2; evaluation datasets and the lab operations sandbox; designed the ten D2 lab requests (ambiguous reference, missing run, typo, copy vs move, narrowing follow-up) with expected outcomes fixed before any run, which Shreya then reviewed; evaluation runner, scoring and summary statistics (Wilson intervals, McNemar tests); evaluation results | [`f5585a9`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/f5585a9) baselines, [`f3acdeb`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/f3acdeb) datasets and sandbox, [`131773f`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/131773f) runner and statistics, [`4f1440c`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/4f1440c) results, [`steward/evaluate.py`](steward/evaluate.py), [`steward/stats.py`](steward/stats.py) |
| Yuvraj Rasal | [YuvrajRasal](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commits/main?author=YuvrajRasal) | LLM judge for silent wrong success; blind hand-check sampler and rating form; blind hand-check of the judge on the final runs (60 items); coordinated the team and wrote the Milestone 2 report sections; reviewed and debugged the evaluation runner, scoring and statistics code | [`178060f`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/178060f) judge, [`cc050f1`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/cc050f1) sampler and form, [`7d7ff93`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/7d7ff93), [`steward/judge.py`](steward/judge.py), [`scripts/handcheck.py`](scripts/handcheck.py), [final labels](runs/judged/hand_check/hand_check_yuvraj.csv) |

**Stakeholder:** Shreya Kale ([ShreyaK1601](https://github.com/ShreyaK1601)) set the requirements
and success criteria, reviewed the lab requests and Steward's plans, and owns this repository
([`cf62b05`](https://github.com/ShreyaK1601/CSE-598_Steward-Capstone-Project/commit/cf62b05) initial baseline runner).

**Shared work outside commits:** all five members attended both stakeholder check-ins (October 26
and November 3).

---

## Baseline reference

The Milestone 1 baseline study, kept for reproducibility. B0 above is this loop.

## Quick start

### Path A: reproduce the baseline offline, no API key

```bash
python3 analyze_failures.py
```

Runs in under a second against committed run artifacts. Requires Python 3.8 or later and nothing
else: no install, no key, no network. This is the fastest way to verify the reported figures.

### Path B: run the baseline live

```bash
./setup.sh
# add QWEN_API_KEY to gorilla/berkeley-function-call-leaderboard/.env
python3 run_baseline.py --limit 20
```

Requires an endpoint key, so see "Getting endpoint access" below first. A measured 20-case run took
6.2 minutes at ten threads. Runtime varies with endpoint load.

---

## Getting endpoint access

The baseline runs against ASU Research Computing's Voyager service, which is free for ASU students
and staff. Reference: <https://docs.rc.asu.edu/ai/api/>.

### 1. Connect to the ASU VPN

Research Computing resources, including the Voyager portal, require the ASU VPN when you are off
campus.

1. Install the Cisco Secure Client, formerly Cisco AnyConnect, from <https://sslvpn.asu.edu> or
   through ASU MyApps.
2. Launch it and enter the VPN address `sslvpn.asu.edu/2fa`.
3. Sign in with your ASU ID and password, then complete two-factor authentication through Duo Push,
   a phone call, or a passcode.

Reference: <https://docs.rc.asu.edu/sslvpn/>.

### 2. Create a Voyager API key

1. Open <https://voyager.rc.asu.edu> and sign in with your ASU credentials.
2. Select the **LLM Access** tab.
3. Click **Create Key** and copy the token, which is shown once.
4. Check **Available Models** for the current model list, context windows, and usage. Any `id`
   listed there is valid as the `model` value.

If a key is exposed, regenerate it in the portal. Rotating a key invalidates the old one. Keys
belong in the `.env` file described below, which `.gitignore` excludes from version control.

The model used for the baseline is `qwen3-235b-a22b-instruct-2507`. If it is unavailable on your
account, any model in the portal list will run, but the reported scores apply only to that model.

---

## Configuration

`setup.sh` writes a starter `.env` into the BFCL checkout at
`gorilla/berkeley-function-call-leaderboard/.env`. Fill in the key:

```bash
QWEN_API_KEY=<your-key>
QWEN_BASE_URL=https://openai.rc.asu.edu/v1
```

| Variable | Required | Purpose |
|---|---|---|
| `QWEN_API_KEY` | Path B | Model endpoint key |
| `QWEN_BASE_URL` | Path B | Endpoint URL. Defaults to Alibaba DashScope if unset, so it must be set |
| `BFCL_HOME` | no | Path to the BFCL checkout, if not the default sibling location |

The endpoint is OpenAI-compatible, so any other OpenAI-compatible provider works by changing
`QWEN_BASE_URL`. Scores will differ if the model differs.

---

## What the baseline does

`run_baseline.py` drives the unmodified BFCL multi-turn loop:

1. Select a slice of `multi_turn_base`, 20 cases by default, and write it to BFCL's `--run-ids` file.
2. Instantiate the stateful simulated backends each case requires, with defined initial state. BFCL
   provides seven: filesystem, travel, ticketing, vehicle control, messaging, trading, and social.
3. Replay a multi-turn conversation. At each turn the model receives the tool schemas and the
   history so far and emits function calls.
4. Execute those calls against live backend state, returning genuine results and errors to the model.
5. After the final turn, serialize backend state and compare it with ground truth.

Step 5 grades the resulting state of the system rather than the text of the call, which is the
property under study and is uncommon among public benchmarks. No agent framework, retry logic, or
recovery logic is used, since the object of measurement is the unassisted model loop. Work built on
this baseline should hold the model fixed so that gains are attributable to the agent design.

---

## Files

| Path | Purpose |
|---|---|
| `run_baseline.py` | Live baseline runner: generate, evaluate, report |
| `analyze_failures.py` | Offline scorer and failure taxonomy, no API key required |
| `setup.sh` | Clone BFCL at the pinned commit, create venv, install, patch, scaffold `.env` |
| `baseline/cached/*.json.gz` | Full 200-case run artifacts, scores and traces |
| `baseline/cached/data_*.csv` | Score tables in the official BFCL format |
| `patches/qwen_vllm_fix.patch` | Handler fixes required for vLLM-served endpoints |
| `examples/multi_turn_20.json` | The default 20-case slice |
| `.env.example` | Template for the two required environment variables |
| `docs/milestone-1/architecture.png` | Planned Steward architecture (Milestone 1) |
| `docs/architecture.png` | Implemented Steward architecture |
| `docs/examples.md`, `scripts/render_examples.py`, `runs/traces/` | Readable execution examples and the traces they come from |
| `docs/poster/Group23_Poster.pdf` | Final poster |
| `steward/` | Steward agent, baselines, datasets, evaluation, judge and command line |
| `tests/test_mechanisms.py` | Offline tests with a scripted model |
| `scripts/handcheck.py` | Builds blind hand-check forms and compares two raters' labels |
| `scripts/guard_replay.py` | Runs ground-truth calls through the guard; any block is a false positive |
| `scripts/final_eval.sh` | The final evaluation, step by step |
| `docs/final-plan.md` | Plan for the final submission |
| `runs/` | Scored results, judge labels, summary and code freeze record |
| `docs/development-notes.md` | Development findings and the undo-on-approval decision |

**Input:** the BFCL dataset, installed with `bfcl_eval`, with no separate download.
**Output:** `<bfcl-root>/capstone_run/result/` for raw traces and `capstone_run/score/` for scores.
Runs write only beneath `capstone_run/`, so they cannot overwrite the committed artifacts.

---

## Commands

```bash
# Reproduce the full 200-case baseline offline (under a second, no key)
python3 analyze_failures.py

# Inspect one failing case in detail
python3 analyze_failures.py --case multi_turn_base_2

# Live runs
python3 run_baseline.py --limit 20        # 20 cases
python3 run_baseline.py --limit 5         # smoke test
python3 run_baseline.py --threads 4       # lower concurrency if the endpoint returns 5xx
python3 run_baseline.py --analyze-only    # re-score an existing run

# Analyze a run produced by run_baseline.py
python3 analyze_failures.py --score <bfcl-root>/capstone_run/score/<model>/multi_turn/BFCL_v4_multi_turn_base_score.json
```

`analyze_failures.py` locates the result file matching a given score file automatically. It skips
the trace-based sections rather than pairing files from different runs.

---

## Expected output

`python3 analyze_failures.py` reports the baseline, a per-backend and per-slice breakdown, the
failure taxonomy, tool-error rates for passing and failing runs, and the precondition analysis:

```
========================================================================
BFCL V4  multi_turn_base  BASELINE
========================================================================
  accuracy  : 55.50%   (111/200 cases passed)
  failures  : 89

0. BASELINE BY WORKLOAD
      GorillaFileSystem       25/ 50 passed = 50.00%
      VehicleControlAPI       30/ 50 passed = 60.00%
      TradingBot              35/ 50 passed = 70.00%
      TravelAPI               21/ 50 passed = 42.00%
      MessageAPI              22/ 40 passed = 55.00%
      TwitterAPI              24/ 39 passed = 61.54%
      TicketAPI               10/ 31 passed = 32.26%

      ops trio (deployment)   16/ 38 passed = 42.11%
      held-out (4 backends)   60/ 92 passed = 65.22%
      all backends           111/200 passed = 55.50%

1. FAILURE TYPE
    66  (74.2%)  instance_state_mismatch
    16  (18.0%)  execution_response_mismatch
     7  ( 7.9%)  empty_turn_model_response

3. TOOL-CALL ERROR RATE  (failed vs passed runs)
  FAILED:  89 cases |   62% hit >=1 tool error |  188/ 950 calls errored (19.8%)
  PASSED: 111 cases |   49% hit >=1 tool error |  112/ 891 calls errored (12.6%)

5. IS THE FAILURE DOMAIN-SPECIFIC?  (single-backend failing cases)
  GorillaFileSystem     44/ 56 errors are precondition ( 79%)
  VehicleControlAPI     13/ 14 errors are precondition ( 93%)
  TravelAPI              7/  7 errors are precondition (100%)
  overall: 64/77 = 83%
```

Two observations that shape the project. First, roughly half of passing runs also hit tool errors
and recovered, so errors alone do not cause failure and the differentiator is recovery quality.
Second, the dominant error is a precondition violation in every backend alike, which is why the
reliability mechanisms are designed to be backend-agnostic.

### Worked failure: `multi_turn_base_2`

```bash
python3 analyze_failures.py --case multi_turn_base_2
```

The conversation asks for `TeamNotes.txt` to be created inside `documents/`, appended to, compared
with `ideas.txt`, and copied to the archive. The model called `cd document`, a typographical error,
received `{"error": "cd: 'document': No such file or directory"}`, and created the file in the root
directory anyway. It later navigated correctly and created the file in the intended location, but
never removed the first one. The final tree holds the file in two places where one was requested,
and the agent would have reported success. Detection and repair both functioned; compensation did
not.

---

## Known limitations

- **Runs are not deterministic.** The Qwen handler sends no `temperature`, so server default
  sampling applies. Expect variation of about two percentage points on the full set and considerably
  more on small slices. A live 20-case run and the cached artifacts both scored 50.00% on the same
  slice but failed a different set of cases. Small slices confirm that the pipeline runs; they do
  not reproduce the 200-case figures. Use Path A for those.
- **Runtime varies with endpoint load.** A 20-case run took 6.2 minutes at ten threads, while a
  3-case run took 7.8 minutes on a different occasion. Individual cases execute 30 to 65 tool calls
  sequentially, so the slowest case gates the run regardless of thread count.
- **The Qwen handler requires patching for vLLM-served endpoints.** Upstream targets Alibaba
  DashScope and fails on zero-argument tool calls and on streaming usage accounting. `setup.sh`
  applies `patches/qwen_vllm_fix.patch`.
- **`generate_with_backoff` performs no retry** despite its name, so transient endpoint errors can
  end a case mid-conversation. Lower `--threads` if this occurs.
- **The `web_search` and `memory` categories are excluded.** Their search quota requirements exceed
  the free tier.
- **BFCL's backends are simulations.** They model neither permissions, quotas, rate limits, nor
  concurrent writers, so benchmark results overstate reliability in deployment.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `could not find the BFCL checkout` | Run `./setup.sh`, or set `BFCL_HOME` |
| `ModuleNotFoundError: soundfile` | `pip install soundfile`; `qwen-agent` imports it without declaring it |
| `QWEN_API_KEY is not set` | Add it to `<bfcl-root>/.env` |
| Python version rejected | BFCL requires 3.10 or later; `uv venv --python 3.11` |
| Repeated 5xx errors mid-run | Lower `--threads`, for example to 4 |
| Requests reach DashScope, not your endpoint | `QWEN_BASE_URL` is unset and defaulted |
| Connection timeouts reaching `openai.rc.asu.edu` | Connect to the ASU VPN at `sslvpn.asu.edu/2fa` |
| `401` or `403` from the endpoint | Key is wrong or rotated; create a new one in the Voyager portal |
