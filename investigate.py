"""Bounded incident investigation for the InferGuard Compose lab."""
import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import urlopen

WORKERS = ("worker1", "worker2", "worker3")
CORE = {
    "up": 'up{job="inferguard"}',
    "stamp": 'timestamp(up{job="inferguard"})',
    "jobs/s": 'rate(inferguard_completed_total{job="inferguard"}[10s])',
    "delay_ms": 'inferguard_service_delay_ms{job="inferguard"}',
    "rejected_10s": 'increase(inferguard_rejected_total{job="inferguard"}[10s])',
    "unavailable": 'ALERTS{job="inferguard",alertname="WorkerUnavailable",alertstate="firing"}',
    "drift": 'ALERTS{job="inferguard",alertname="WorkerDelayDrift",alertstate="firing"}',
}
TOOLS = {
    "peak queue depth over 1m": 'max_over_time(inferguard_queued{job="inferguard"}[1m])',
    "delay changes over 5m": 'changes(inferguard_service_delay_ms{job="inferguard"}[5m])',
    "missed scrapes over 5m": 'count_over_time(up{job="inferguard"}[5m])-sum_over_time(up{job="inferguard"}[5m])',
    "counter resets over 5m": 'resets(inferguard_completed_total{job="inferguard"}[5m])',
}
RANKER = """
import json,sys
from model_lab import Decoder
payload=json.load(sys.stdin)
prompt='<|im_start|>user\\nChoose the most useful next investigation for this server incident. Answer with one letter.\\n'+payload['prompt']+'<|im_end|>\\n<|im_start|>assistant\\n'
print(next(Decoder().tokens(prompt, payload['choices'])))
"""


def query(expr, stamp):
    url = "http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": expr, "time": stamp})
    with urlopen(url, timeout=4) as response:
        reply = json.load(response)
    if reply["status"] != "success" or reply["data"]["resultType"] != "vector" or reply.get("warnings"):
        raise ValueError("Prometheus query incomplete")
    result = {}
    for row in reply["data"]["result"]:
        instance = row["metric"]["instance"]
        name = instance.removesuffix(":8080")
        value = float(row["value"][1])
        if (instance != name+":8080" or name not in WORKERS or name in result
                or not math.isfinite(value) or value < 0):
            raise ValueError("Unknown, duplicate or invalid series")
        result[name] = value
    return result


def state(worker):
    if worker not in WORKERS:
        raise ValueError("Unknown worker")
    return subprocess.check_output(["docker", "compose", "-f", "compose.yaml", "-p", "inferguard",
                                    "ps", "--all", "--format", "{{.State}}", worker],
                                   timeout=8, text=True).strip()


def decide(m, now, inspect=state):
    def hold(message):
        return "review", message, None

    if any(set(m[k]) != set(WORKERS) for k in ("up", "stamp")):
        return hold("Inventory is incomplete.")
    if any(not -1 <= now-t <= 6 for t in m["stamp"].values()):
        return hold("Scrapes are stale or clocks disagree.")
    if any(v not in (0, 1) for v in m["up"].values()):
        return hold("Invalid reachability sample.")
    down = {w for w in WORKERS if m["up"][w] == 0}
    live = set(WORKERS) - down
    if len(down) > 1 or any(m["jobs/s"].get(w, 0) <= 0 or w not in m["delay_ms"]
                            or w not in m["rejected_10s"] for w in live):
        return hold("Multiple failures or incomplete performance evidence.")
    busy = sorted(w for w in live if m["rejected_10s"][w] > 0)
    changed = {w for w in live if m["delay_ms"][w] != 40}
    if m["unavailable"] != {w: 1 for w in down} or m["drift"] != {w: 1 for w in changed}:
        return hold("Firing alerts and measured conditions disagree.")
    if sum(map(bool, (down, changed, busy))) > 1 or len(changed) > 1:
        return hold("Multiple incident signals overlap. Inspect the fleet before intervening.")
    if busy:
        advice = "Review capacity and reduce admission." if len(busy) > 1 else "Inspect routing to this worker."
        return "saturation", f"{', '.join(busy)} rejected jobs in the last 10 seconds. {advice}", None
    if down:
        w = next(iter(down))
        mode = inspect(w)
        if mode != "exited":
            return hold(f"{w} failed scrapes but Docker reports {mode or 'unknown'}. Check maintenance status.")
        return "outage", f"{w} is exited and its alert is firing. The exit cause is unknown.", "start:"+w
    if changed:
        w = next(iter(changed))
        rate = m["jobs/s"][w]
        peers = sum(m["jobs/s"][p] for p in live if p != w)/2
        if m["delay_ms"][w] != 160 or rate >= peers/2 or inspect(w) != "running":
            return hold("The configured delay changed without sufficient evidence for a reset.")
        return ("drift", f"{w} is configured at 160 ms instead of 40 ms. It completed {rate:.2f} jobs/s "
                f"against a peer mean of {peers:.2f}. Restore the lab delay.", "reset-delay:"+w)
    return "healthy", "All workers have positive throughput, expected limits and no recent rejections.", None


def choose(metrics, trace, options):
    letters = list("ABCD"[:len(options)])
    prompt = json.dumps({k: v for k, v in metrics.items() if k != "stamp"}) + "\n"
    prompt += json.dumps(trace) + "\n" + "\n".join(f"{k}. {v}" for k, v in zip(letters, options))
    result = subprocess.run(["docker", "run", "--rm", "-i", "--network", "none", "--read-only",
                             "inferguard-model:ci", "python", "-c", RANKER],
                            input=json.dumps(dict(prompt=prompt, choices=letters)), text=True,
                            capture_output=True, check=True, timeout=30)
    return int(result.stdout)


def investigate(read=query, inspect=state, select=choose):
    now = time.time()
    report = dict(utc=datetime.fromtimestamp(now, timezone.utc).isoformat(), metrics={}, trace=[],
                  status="review", plan=None, outcome="No change")
    try:
        m = report["metrics"]
        for key, expr in CORE.items():
            m[key] = read(expr, now)
        status, reason, plan = decide(m, now, inspect)
        if status not in ("review", "healthy"):
            options = list(TOOLS)
            for _ in range(2):
                idx = select(m, report["trace"], options)
                if type(idx) is not int or not 0 <= idx < len(options):
                    raise ValueError("Invalid tool selection")
                tool = options.pop(idx)
                values = read(TOOLS[tool], now)
                if any(m["up"][w] and w not in values for w in WORKERS):
                    raise ValueError("Missing historical evidence")
                report["trace"].append({"tool": tool, "values": values})
            for item in report["trace"]:
                if item["tool"] in ("counter resets over 5m", "delay changes over 5m"):
                    if any(v >= 3 for v in item["values"].values()):
                        status, plan = "review", None
                        reason += " Repeated changes in recent history require review before intervention."
        report.update(status=status, reason=reason, plan=plan)
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError) as error:
        report["reason"] = f"Incomplete investigation ({type(error).__name__}). Review telemetry and model availability."
    return report


def submit(report, command):
    plan = report["plan"]
    if not plan:
        return
    if plan not in {a+":"+w for a in ("reset-delay", "start") for w in WORKERS}:
        raise ValueError("Plan outside lab policy")
    report["outcome"] = "Verification incomplete. Check the controller log."
    run = subprocess.run(command+["--apply", "--expect", plan], text=True, capture_output=True, timeout=120)
    report["controller"] = run.stderr
    if run.returncode == 0 and "recovered worker="+plan.split(":")[1] in run.stderr:
        report["outcome"] = "Recovery verified"


def markdown(r):
    lines = [f"### InferGuard · {r['status']}", "", r["utc"], "", r["reason"], "",
             f"Plan: {r['plan'] or 'withhold'} · {r['outcome']}", "",
             "| Evidence | worker1 | worker2 | worker3 |", "|---|---:|---:|---:|"]
    rows = [(k, v) for k, v in r["metrics"].items() if k != "stamp"]
    rows += [(step["tool"], step["values"]) for step in r["trace"]]
    for name, values in rows:
        cells = [f"{values[w]:.2f}" if w in values else "—" for w in WORKERS]
        lines.append("| " + " | ".join([name]+cells) + " |")
    lines += ["", "A dash means no series returned. Historical windows include only retained samples.", ""]
    return "\n".join(lines)+"\n"


def save(r, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    key = r["utc"].replace(":", "-")
    (folder/(key+".json")).write_text(json.dumps(r, indent=2))
    text = markdown(r)
    (folder/(key+".md")).write_text(text)
    print(text, flush=True)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="allow one fresh Go-validated recovery")
    args = parser.parse_args()
    report = investigate()
    try:
        if args.apply:
            submit(report, ["go", "run", "controller.go"])
    finally:
        save(report, "inferguard-reports")
