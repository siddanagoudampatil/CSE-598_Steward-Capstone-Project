#!/usr/bin/env python3
"""Per-call LLM cost and latency from Steward's recorded per-step arrays.

Reads JSON-lines records (optionally .gz) whose rows carry input_token_count,
output_token_count and latency, nested [turn][step]. One element is one model call.

  --steward     rows written by steward/evaluate.py run_case (runs/raw/<set>/<system>_r<n>.jsonl
                and the copies in runs/traces/). Latency comes from ReliableHandler._query_prompting
                (steward/agent.py:62-64): from before the first attempt until the stream was fully
                read, including endpoint retries and backoff sleeps.
  --bfcl-stock  rows written by the stock BFCL generator (baseline/cached/multi_turn_base_result.json.gz).
                Its latency comes from upstream code not in this repository; the interval is unverified,
                so it is reported separately and never pooled with --steward.

Planner and review tokens are per-case sums with no timing: reported, not counted as calls.
--per-case adds a per-case summary of the --steward rows that includes them in tokens and cost.
Judge calls (steward/judge.py) record no tokens or timing and are in neither summary.
The records name no model: pass it with --model. An input count of 0 means the server sent no
usage (patches/qwen_vllm_fix.patch records 0), so that call is not cost-eligible. No price is assumed.

    python scripts/llm_cost_latency.py --model PROVIDER:MODEL \
        --price PROVIDER:MODEL:input=<USD_PER_TOKEN> --price PROVIDER:MODEL:output=<USD_PER_TOKEN> \
        --steward 'runs/traces/*/*.jsonl' --bfcl-stock baseline/cached/multi_turn_base_result.json.gz
"""

import argparse
import csv
import glob
import gzip
import json
import math
import statistics
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

ARRAYS = ("input_token_count", "output_token_count", "latency")
CATEGORIES = ("input", "output")
MISSING = "<missing>"
INTERVAL = {
    "steward": "seconds from before the first attempt until the stream was fully read; includes "
               "endpoint retries, backoff sleeps and server queueing (steward/agent.py:62-64)",
    "bfcl-stock": "seconds as measured by the stock BFCL handler, whose code is not in this "
                  "repository; what the interval covers is unverified",
}


def is_count(x):
    return isinstance(x, int) and not isinstance(x, bool)


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def nearest_rank(ordered, p):
    """Nearest-rank percentile: the value at rank ceil(p/100 * N) of the sorted values."""
    return ordered[max(1, math.ceil(p / 100 * len(ordered))) - 1]


def expand(patterns):
    paths, resolved = [], set()
    for pattern in patterns:
        hits = sorted(glob.glob(pattern))
        if not hits:
            sys.exit(f"error: no file matches {pattern}")
        for hit in hits:
            if Path(hit).resolve() not in resolved:
                resolved.add(Path(hit).resolve())
                paths.append(hit)
    return paths


class Group:
    def __init__(self, kind):
        self.kind = kind
        self.files = self.rows = self.duplicate_rows = 0
        self.skipped_rows = Counter()
        self.calls = []
        self.cases = []
        self.planner_rows = self.planner_in = self.planner_out = 0


def load(group, path, seen):
    group.files += 1
    opener = gzip.open(path, "rt") if path.endswith(".gz") else open(path)
    with opener as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                group.skipped_rows["line is not valid JSON"] += 1
                continue
            if not isinstance(row, dict) or "id" not in row:
                group.skipped_rows["row has no case id"] += 1
                continue
            arrays = [row.get(name) for name in ARRAYS]
            if not all(isinstance(a, list) for a in arrays):
                group.skipped_rows["row has no per-step token and latency arrays"] += 1
                continue
            # The same run can be saved twice (runs/raw and its copy in runs/traces). Identical
            # case id and identical per-step arrays, float latencies included, mean the same row.
            signature = (group.kind, row["id"], json.dumps(arrays))
            if signature in seen:
                group.duplicate_rows += 1
                continue
            seen.add(signature)
            group.rows += 1
            extra = row["steward"] if isinstance(row.get("steward"), dict) else {}
            retries = extra.get("endpoint_retries")
            stats = extra.get("stats") if isinstance(extra.get("stats"), dict) else {}
            planner = None
            if is_count(stats.get("planner_input_tokens")) and is_count(stats.get("planner_output_tokens")):
                planner = (stats["planner_input_tokens"], stats["planner_output_tokens"])
                group.planner_rows += 1
                group.planner_in += planner[0]
                group.planner_out += planner[1]
            case = {"file": path, "dataset": Path(path).parent.name, "id": row["id"],
                    "planner": planner, "calls": []}
            group.cases.append(case)
            for turn in range(max(map(len, arrays))):
                per_turn = [a[turn] if turn < len(a) and isinstance(a[turn], list) else [] for a in arrays]
                for step in range(max(map(len, per_turn))):
                    inp, out, lat = (v[step] if step < len(v) else MISSING for v in per_turn)
                    call = {"file": path, "id": row["id"], "turn": turn, "step": step,
                            "input": inp, "output": out, "latency": lat,
                            "retries": retries if is_count(retries) else None}
                    group.calls.append(call)
                    case["calls"].append(call)


def latency_problem(value):
    if value is MISSING:
        return "no latency entry for this step"
    if not is_number(value) or value < 0:
        return "latency is not a non-negative number"
    return None


def token_problem(inp, out):
    if inp is MISSING or out is MISSING:
        return "no token entry for this step"
    if not (is_count(inp) and is_count(out)) or inp < 0 or out < 0:
        return "token count is not a non-negative integer"
    if inp == 0:
        # patches/qwen_vllm_fix.patch records 0 for both counts when the stream carried no usage.
        return "no usage returned by the server (recorded as 0 input tokens)"
    return None


def parse_prices(items):
    prices = {}
    for item in items:
        try:
            key, value = item.rsplit("=", 1)
            provider, rest = key.split(":", 1)
            model, category = rest.rsplit(":", 1)
            usd = Decimal(value)
        except (ValueError, InvalidOperation):
            sys.exit(f"error: --price {item!r}: expected PROVIDER:MODEL:CATEGORY=USD_PER_TOKEN")
        if category not in CATEGORIES:
            sys.exit(f"error: --price {item!r}: the records hold only {' and '.join(CATEGORIES)} token "
                     f"counts, so there is no {category!r} count to price")
        if not usd.is_finite() or usd < 0:
            sys.exit(f"error: --price {item!r}: the price must be a non-negative number")
        if (provider, model, category) in prices:
            sys.exit(f"error: --price {item!r}: given twice")
        prices[(provider, model, category)] = usd
    return prices


def mean(total, n):
    return total / n if n else None


def show(value, fmt):
    return "n/a (no eligible calls)" if value is None else format(value, fmt)


def report(group, provider, model, prices, per_call):
    calls, skipped = group.calls, Counter()
    lat_ok, tok_ok = [], []
    for call in calls:
        problem = latency_problem(call["latency"])
        call["lat_ok"] = problem is None
        if problem:
            skipped["latency: " + problem] += 1
        problem = token_problem(call["input"], call["output"])
        call["tok_ok"] = problem is None
        if problem:
            skipped["tokens and cost: " + problem] += 1
        if call["lat_ok"]:
            lat_ok.append(call)
        if call["tok_ok"]:
            tok_ok.append(call)
    priced = bool(prices)
    cost_ok = tok_ok if priced else []
    both = [c for c in (cost_ok if priced else tok_ok) if c["lat_ok"]]

    print(f"\n== {group.kind}: {provider}:{model} (model given by --model; the records do not name it)")
    print(f"latency interval: {INTERVAL[group.kind]}")
    print(f"files read: {group.files}; rows (cases): {group.rows}; identical duplicate rows dropped: "
          f"{group.duplicate_rows}")
    for reason, n in sorted(group.skipped_rows.items()):
        print(f"  rows skipped, {reason}: {n}")
    print(f"model calls (one per element of the per-step arrays): {len(calls)}")
    print(f"  included in latency metrics: {len(lat_ok)}")
    print(f"  included in token metrics:   {len(tok_ok)}")
    print("  included in cost metrics:    " + (f"{len(cost_ok)}" if priced else "0 (no --price given)"))
    print(f"  with latency and {'cost' if priced else 'token'} data: {len(both)}")
    for reason, n in sorted(skipped.items()):
        print(f"  calls excluded from {reason}: {n}")

    total_in = sum(c["input"] for c in tok_ok)
    total_out = sum(c["output"] for c in tok_ok)
    print(f"input tokens:  total {total_in}, mean {show(mean(total_in, len(tok_ok)), '.1f')} per call")
    print(f"output tokens: total {total_out}, mean {show(mean(total_out, len(tok_ok)), '.1f')} per call")

    if lat_ok:
        ordered = sorted(c["latency"] for c in lat_ok)
        print(f"end-to-end latency, seconds, nearest-rank percentiles over {len(ordered)} calls: "
              f"p50 {nearest_rank(ordered, 50):.3f}, p95 {nearest_rank(ordered, 95):.3f}, "
              f"max {ordered[-1]:.3f}")
    else:
        print("end-to-end latency: n/a (no eligible calls)")

    known = [c for c in calls if c["retries"] is not None]
    retried = sum(1 for c in known if c["retries"] > 0)
    print(f"calls in cases whose endpoint_retries > 0: {retried} (latency includes retries and backoff; "
          f"tokens are the final attempt's); calls with no retry count recorded: {len(calls) - len(known)}")
    if group.planner_rows:
        print(f"not counted as calls: planner and review tokens, recorded only as per-case sums with no "
              f"timing, in {group.planner_rows} rows: input {group.planner_in}, output {group.planner_out}")

    if not priced:
        print("cost: not computed (no --price given)")
        return
    p_in, p_out = prices[(provider, model, "input")], prices[(provider, model, "output")]
    total = Decimal(0)
    for call in cost_ok:
        call["usd"] = Decimal(call["input"]) * p_in + Decimal(call["output"]) * p_out
        total += call["usd"]
        per_call.append((group.kind, call))
    print(f"cost, USD: total {total:f} over {len(cost_ok)} calls, mean "
          f"{show(mean(total, len(cost_ok)), '.8f')} per call")


def per_case(group, provider, model, prices):
    """Per-case totals: agent steps plus the planner and review sums. Needs report() first."""
    print(f"\n== per-case summary: {group.kind}")
    included, skipped = [], Counter()
    for case in group.cases:
        if not case["calls"]:
            skipped["case has no agent-step calls"] += 1
        elif not all(c["tok_ok"] for c in case["calls"]):
            skipped["an agent step has no usable token counts"] += 1
        elif case["planner"] is None:
            skipped["no planner and review token sums recorded"] += 1
        else:
            included.append(case)
    print(f"cases: {len(group.cases)}; included: {len(included)}")
    for reason, n in sorted(skipped.items()):
        print(f"  cases skipped, {reason}: {n}")
    if not included:
        return
    datasets = Counter(c["dataset"] for c in included)
    tasks = Counter((c["dataset"], c["id"]) for c in included)
    print(f"distinct tasks: {len(tasks)}; cases by folder: "
          + ", ".join(f"{d} {n}" for d, n in sorted(datasets.items()))
          + " (a case is one run of one task; repeats of the same task count separately)")
    print("judge calls are excluded: steward/judge.py records no tokens or timing for them")

    priced = bool(prices)
    if priced:
        p_in, p_out = prices[(provider, model, "input")], prices[(provider, model, "output")]
    rows = []
    for case in included:
        a_in = sum(c["input"] for c in case["calls"])
        a_out = sum(c["output"] for c in case["calls"])
        r_in, r_out = case["planner"]
        row = {"dataset": case["dataset"], "agent": a_in + a_out, "planner": r_in + r_out,
               "agent_in": a_in, "agent_out": a_out, "planner_in": r_in, "planner_out": r_out}
        if priced:
            row["agent_usd"] = Decimal(a_in) * p_in + Decimal(a_out) * p_out
            row["planner_usd"] = Decimal(r_in) * p_in + Decimal(r_out) * p_out
            row["usd"] = row["agent_usd"] + row["planner_usd"]
        row["total"] = row["agent"] + row["planner"]
        rows.append(row)

    def line(label, key, fmt, subset):
        values = [r[key] for r in subset]
        print(f"  {label:<34} mean {format(sum(values) / len(values), fmt)}, "
              f"median {format(statistics.median(values), fmt)}")

    for name, subset in [("all included cases", rows)] + [
            (f"folder {d}", [r for r in rows if r["dataset"] == d]) for d in sorted(datasets)]:
        print(f"{name} ({len(subset)} cases); median = middle value, or the mean of the two middle values")
        line("tokens per case, agent steps", "agent", ".1f", subset)
        line("  of which input", "agent_in", ".1f", subset)
        line("  of which output", "agent_out", ".1f", subset)
        line("tokens per case, planner+review", "planner", ".1f", subset)
        line("  of which input", "planner_in", ".1f", subset)
        line("  of which output", "planner_out", ".1f", subset)
        line("tokens per case, total", "total", ".1f", subset)
        if priced:
            line("cost per case, USD, total", "usd", ".6f", subset)
            line("cost per case, USD, agent steps", "agent_usd", ".6f", subset)
            line("cost per case, USD, planner+review", "planner_usd", ".6f", subset)
        tokens = sum(r["total"] for r in subset)
        share = 100 * sum(r["planner"] for r in subset) / tokens
        text = f"  planner+review share of all tokens: {share:.1f}%"
        if priced:
            usd = sum(r["usd"] for r in subset)
            text += f"; of all cost: {100 * sum(r['planner_usd'] for r in subset) / usd:.1f}%"
        print(text)

    lat = sorted(c["latency"] for case in included for c in case["calls"] if c["lat_ok"])
    if lat:
        print(f"agent-step latency, end-to-end per model call on a shared university endpoint, "
              f"including server queueing, retries and backoff; seconds, nearest-rank, {len(lat)} calls: "
              f"p50 {nearest_rank(lat, 50):.3f}, p95 {nearest_rank(lat, 95):.3f}, max {lat[-1]:.3f}")
    print("planner and review calls have no recorded timing and are not in the latency figures")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--steward", nargs="+", default=[], metavar="PATH_OR_GLOB",
                        help="rows written by steward/evaluate.py (runs/raw, runs/traces)")
    parser.add_argument("--bfcl-stock", nargs="+", default=[], metavar="PATH_OR_GLOB",
                        help="rows written by the stock BFCL generator")
    parser.add_argument("--model", required=True, metavar="PROVIDER:MODEL",
                        help="the model that served every call in the inputs")
    parser.add_argument("--price", action="append", default=[],
                        metavar="PROVIDER:MODEL:CATEGORY=USD_PER_TOKEN",
                        help="CATEGORY is input or output; give both for --model, or neither")
    parser.add_argument("--per-case", action="store_true",
                        help="add a per-case summary of the --steward rows, planner and review included")
    parser.add_argument("--per-call-csv", metavar="PATH",
                        help="write the per-call costs to this CSV instead of stdout")
    args = parser.parse_args()

    if not (args.steward or args.bfcl_stock):
        parser.error("give --steward and/or --bfcl-stock")
    if ":" not in args.model:
        parser.error("--model must be PROVIDER:MODEL")
    provider, model = args.model.split(":", 1)
    prices = parse_prices(args.price)
    if prices:
        missing = [c for c in CATEGORIES if (provider, model, c) not in prices]
        if missing:
            sys.exit(f"error: no {' or '.join(missing)} price for {provider}:{model}; "
                     "no price is assumed")
        unused = sorted(k for k in prices if k[:2] != (provider, model))
        if unused:
            print(f"warning: prices for other models are ignored: {unused}", file=sys.stderr)

    seen, per_call = set(), []
    for kind, patterns in (("steward", args.steward), ("bfcl-stock", args.bfcl_stock)):
        if not patterns:
            continue
        group = Group(kind)
        for path in expand(patterns):
            load(group, path, seen)
        report(group, provider, model, prices, per_call)
        if args.per_case and kind == "steward":
            per_case(group, provider, model, prices)
    if args.steward and args.bfcl_stock:
        print("\nThe two sources measure latency over different intervals and are never pooled.")

    if not per_call:
        return
    header = ["source", "file", "case_id", "turn", "step", "input_tokens", "output_tokens",
              "latency_s", "usd"]
    out = open(args.per_call_csv, "w", newline="") if args.per_call_csv else sys.stdout
    if not args.per_call_csv:
        print("\nper-call cost (cost-eligible calls)")
    writer = csv.writer(out)
    writer.writerow(header)
    for kind, c in per_call:
        writer.writerow([kind, c["file"], c["id"], c["turn"], c["step"], c["input"], c["output"],
                         f"{c['latency']:.3f}" if c["lat_ok"] else "", f"{c['usd']:f}"])
    if args.per_call_csv:
        out.close()
        print(f"\nper-call costs written to {args.per_call_csv}")


if __name__ == "__main__":
    main()
