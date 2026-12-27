"""Measure subprocess crash recovery separately from investigator rule coverage."""
import argparse
import asyncio
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import random
from statistics import median

from investigate import WORKERS, decide
from lab import COUNT, RATE, Trial


async def measure(rounds, seed, path):
    rng = random.Random(seed)
    data = dict(utc=datetime.now(timezone.utc).isoformat(), seed=seed, rounds=rounds,
                platform=platform.system(), arch=platform.machine(), python=platform.python_version(),
                requests_per_trial=COUNT, requests_per_second=RATE, trials=[])
    for i in range(rounds):
        fault = rng.randrange(36, 91)
        order = ["healthy", "immediate", "delayed"]
        rng.shuffle(order)
        for policy in order:
            injected = None if policy == "healthy" else fault
            row = dict(round=i+1, policy=policy, fault_request=injected)
            try:
                trial = Trial(delay=int(policy == "delayed"),
                              faults=() if injected is None else (injected,))
                result = await trial.run()
                row.update(completions=len(result.pop("requests")), **result)
            except Exception as error:
                row.update(error=type(error).__name__ + " " + str(error))
            data["trials"].append(row)
            path.write_text(json.dumps(data, indent=2) + "\n")
    return data


def cases():
    """Each fixture has a hand-specified expected label and permissible plan."""
    for i, w in enumerate(WORKERS):
        peer = WORKERS[(i+1) % len(WORKERS)]
        for case, label, plan in [
            ("baseline", "healthy", None),
            ("slow but processing", "healthy", None),
            ("exited", "outage", "start:"+w),
            ("paused", "review", None),
            ("two down", "review", None),
            ("delay", "drift", "reset-delay:"+w),
            ("weak slowdown", "review", None),
            ("missing alert", "review", None),
            ("overlap", "review", None),
            ("single queue", "saturation", None),
            ("fleet load", "saturation", None),
            ("stale", "review", None),
            ("missing rate", "review", None),
        ]:
            m = {key: dict.fromkeys(WORKERS, value) for key, value in
                 [("up", 1), ("stamp", 100), ("jobs/s", 22),
                  ("delay_ms", 40), ("rejected_10s", 0)]}
            m.update(unavailable={}, drift={})
            modes = dict.fromkeys(WORKERS, "running")
            if case in ("exited", "paused", "two down"):
                for target in ([w, peer] if case == "two down" else [w]):
                    m["up"][target] = 0
                    m["unavailable"][target] = 1
                    modes[target] = "paused" if case == "paused" else "exited"
                    for key in ("jobs/s", "delay_ms", "rejected_10s"):
                        del m[key][target]
            if case in ("delay", "weak slowdown", "missing alert", "overlap"):
                m["delay_ms"][w] = 160
                m["jobs/s"][w] = 15 if case == "weak slowdown" else 6
                if case != "missing alert":
                    m["drift"][w] = 1
            if case in ("single queue", "fleet load", "overlap"):
                m["rejected_10s"][w] = 8
            if case == "fleet load":
                m["rejected_10s"][peer] = 4
            if case == "slow but processing":
                m["jobs/s"][w] = 12
            if case == "stale":
                m["stamp"][w] = 90
            if case == "missing rate":
                del m["jobs/s"][w]
            actual, reason, action = decide(m, 100, modes.__getitem__)
            yield dict(case=case, worker=w, expected=label, expected_plan=plan,
                       actual=actual, plan=action, reason=reason)


def distribution(values):
    ordered = sorted(values)
    return f"{median(ordered):.2f} / {ordered[math.ceil(.95*len(ordered))-1]:.2f}"


def summarize(data):
    rows = data["trials"]
    rounds = data["rounds"]
    checks = data["checks"]
    groups = {name: sorted([r for r in rows if r["policy"] == name], key=lambda r: r["round"])
              for name in ("healthy", "immediate", "delayed")}
    healthy, immediate, delayed = groups.values()
    if rounds < 1 or len(rows) != 3*rounds or any(
            [r["round"] for r in group] != list(range(1, rounds+1)) for group in groups.values()):
        raise ValueError("Incomplete benchmark or duplicate trial")
    for r in rows:
        if "error" in r or r["completions"] != data["requests_per_trial"]:
            raise ValueError(f"Failed trial in round {r['round']} ({r['policy']}). Inspect raw JSON.")
        if r["policy"] != "healthy" and (r["restarts"] != 1 or r["recovery_ms"] is None
                or r["detection_ms"] is None or not 0 <= r["detection_ms"] <= r["recovery_ms"]):
            raise ValueError("Unverified recovery. Inspect raw JSON.")
    if any(a["fault_request"] is None or a["fault_request"] != b["fault_request"]
           for a, b in zip(immediate, delayed)):
        raise ValueError("Mismatched fault requests")
    difference = median(b["recovery_ms"]-a["recovery_ms"] for a, b in zip(immediate, delayed))
    false = sum(r["restarts"] > 0 for r in healthy)
    labels = sum(c["expected"] == c["actual"] for c in checks)
    plans = sum(c["expected_plan"] == c["plan"] for c in checks)
    hold = [c for c in checks if c["expected_plan"] is None]
    writes = sum(c["plan"] is not None for c in hold)
    lines = [
        "# InferGuard benchmark", "",
        f"Started {data['utc']} · {data['platform']} {data['arch']} · Python {data['python']} · Seed {data['seed']}", "",
        "## Local subprocess experiment", "",
        f"{rounds} randomized blocks, {len(rows)} trials, {sum(r['completions'] for r in rows):,} validated completions. "
        f"Each trial sends {data['requests_per_trial']} requests at {data['requests_per_second']} requests/s to three workers.", "",
        "| Restart policy | Crashes | Detection (ms) | Verified recovery (ms) |",
        "| --- | ---: | ---: | ---: |"]
    for title, group in [("Immediate", immediate), ("One-second delay", delayed)]:
        lines.append(f"| {title} | {len(group)} | {distribution([r['detection_ms'] for r in group])} | "
                     f"{distribution([r['recovery_ms'] for r in group])} |")
    lines.extend(["", "Times show median / nearest-rank P95 across trials. At ten trials P95 is the maximum.", "",
                  f"Median paired difference (delayed minus immediate) was **{difference:,.2f} ms**. "
                  f"Unnecessary restarts occurred in **{false}/{rounds}** healthy trials.", "",
                  "Both clocks start when the parent injects the crash. Detection ends when the parent confirms child exit. "
                  "Recovery ends after three consecutive completions under 100 ms with an empty worker queue. "
                  "Each pair uses the same request and worker. The delayed policy deliberately sleeps one second before spawning. "
                  "The workload uses compression and a 40 ms sleep. These timings cannot establish production or human response times.", "",
                  "## Diagnosis rule checks", "",
                  f"- Correct labels: {labels}/{len(checks)}",
                  f"- Exact plan matches, including withheld actions: {plans}/{len(checks)}",
                  f"- Incorrect repair proposals when no action was allowed: {writes}/{len(hold)}", "",
                  "These are hand-labeled synthetic snapshots of 13 conditions across three worker positions. "
                  "They exercise investigate.decide with supplied container states. They measure rule behavior only. "
                  "The model, Prometheus, Docker and Kubernetes are outside this benchmark.", ""])
    lines.extend(["## Paired recovery times", "",
                  "| Round | Fault request | Worker | Immediate (ms) | Delayed (ms) | Difference (ms) |",
                  "| ---: | ---: | ---: | ---: | ---: | ---: |"])
    for a, b in zip(immediate, delayed):
        fault = a["fault_request"]
        lines.append(f"| {a['round']} | {fault} | {fault % 3 + 1} | {a['recovery_ms']:.2f} | "
                     f"{b['recovery_ms']:.2f} | {b['recovery_ms']-a['recovery_ms']:.2f} |")
    lines.extend(["", "[Raw trial events and diagnosis decisions](results.json)", ""])
    return "\n".join(lines), false == 0 and labels == plans == len(checks)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("inferguard-benchmark"))
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("rounds must be positive")
    args.output.mkdir(parents=True, exist_ok=False)
    path = args.output / "results.json"
    data = await measure(args.rounds, args.seed, path)
    data["checks"] = list(cases())
    path.write_text(json.dumps(data, indent=2) + "\n")
    report, passed = summarize(data)
    (args.output / "README.md").write_text(report)
    print(report)
    if not passed:
        raise SystemExit("Unexpected restart or decision mismatch")


if __name__ == "__main__":
    asyncio.run(main())
