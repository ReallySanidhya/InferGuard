"""Exercise only the InferGuard Compose project launched for this test."""
import json
import investigate
import subprocess
import tempfile
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlencode
from urllib.request import urlopen


def read(url):
    with urlopen(url, timeout=4) as response:
        return json.load(response)


def query(expr):
    data = read("http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": expr}))
    return {row["metric"]["instance"]: float(row["value"][1]) for row in data["data"]["result"]}


def wait_for(label, check, seconds=75):
    deadline = monotonic() + seconds
    last = None
    while monotonic() < deadline:
        try:
            last = check()
            if last:
                print("PASS", label, flush=True)
                return
        except (OSError, ValueError) as error:
            last = error
        sleep(2)
    raise RuntimeError(f"Timeout checking {label}, last result {last}")


def healthy():
    targets = {f"worker{i}:8080" for i in range(1, 4)}
    up = query('up{job="inferguard"}')
    traffic = query("rate(inferguard_completed_total[10s])")
    return up.keys() == targets == traffic.keys() and min(up.values()) == 1 and min(traffic.values()) > 0


def dashboard():
    board = read("http://127.0.0.1:3000/api/dashboards/uid/inferguard")["dashboard"]
    base = "http://127.0.0.1:3000/api/datasources/proxy/uid/ig-prom/api/v1/query?"
    return len(board["panels"]) == 8 and all(
        read(base+urlencode({"query": p["targets"][0]["expr"]}))["data"]["result"]
        for p in board["panels"])


def compose(action):
    subprocess.run(["docker", "compose", "-f", "compose.yaml", "-p", "inferguard",
                    action, "worker3"], check=True, timeout=30)


def investigation(expected, controller=None):
    report = investigate.investigate()
    if controller and report["status"] == expected:
        investigate.submit(report, [controller])
    investigate.save(report, "inferguard-reports")
    if report["status"] != expected:
        raise RuntimeError(f"Expected {expected}, got {report['status']}")
    if expected in ("outage", "drift", "saturation") and len(report["trace"]) != 2:
        raise RuntimeError("Missing model tool choices")
    if controller and report["outcome"] != "Recovery verified":
        raise RuntimeError(report.get("controller", "No recovery"))
    return report


def drill(controller):
    alert = 'ALERTS{alertname="WorkerUnavailable",alertstate="firing",instance="worker3:8080"}'
    wait_for("three workers processing jobs", healthy)
    wait_for("Grafana dashboard and eight queries", dashboard)

    investigation("healthy")
    # A missed scrape alone does not justify starting a container.
    compose("pause")
    try:
        wait_for("paused worker firing alert", lambda: query(alert))
        investigation("review")
        result = subprocess.run([controller, "--apply"], capture_output=True,
                                text=True, timeout=25)
        print(result.stderr, flush=True)
        if result.returncode == 0 or "expected one exited container" not in result.stderr or "action=start" in result.stderr:
            raise RuntimeError("Controller failed to reject a paused container")
        print("PASS paused worker refused", flush=True)
    finally:
        compose("unpause")
    wait_for("pause alert cleared", lambda: healthy() and not query(alert))

    # The supervisor must discover the target itself. No start in the success path.
    compose("stop")
    try:
        wait_for("worker 3 alert", lambda: query(alert))
        if query('up{job="inferguard"}') != {"worker1:8080": 1, "worker2:8080": 1, "worker3:8080": 0}:
            raise RuntimeError("Unexpected peer state")
        if investigation("outage")["plan"] != "start:worker3":
            raise RuntimeError("Unexpected outage plan")
        wrong = subprocess.run([controller, "--apply", "--expect", "start:worker1"],
                               capture_output=True, text=True, timeout=15)
        if not wrong.returncode or "requested plan does not match" not in wrong.stderr or "action=" in wrong.stderr:
            raise RuntimeError("Incorrect target was not refused")
        print("PASS mismatched recovery plan blocked", flush=True)
        preview = subprocess.run([controller], capture_output=True, text=True, check=True, timeout=20)
        print(preview.stderr, flush=True)
        if "would start worker3" not in preview.stderr or not query(alert):
            raise RuntimeError("Dry run did not preserve the incident")
        start = monotonic()
        subprocess.run([controller, "--apply"], check=True, timeout=100)
        wait_for("processing resumed and alert cleared", lambda: healthy() and not query(alert))
        print(f"PASS controller launch to verified recovery: {monotonic()-start:.2f}s", flush=True)
    except BaseException:
        print("FAIL restoring worker3 for cleanup", flush=True)
        compose("start")
        raise


def lab_signal(service, signal):
    if service not in ("worker2", "traffic") or signal not in ("SIGUSR1", "SIGUSR2"):
        raise ValueError("Unsupported lab signal")
    subprocess.run(["docker", "compose", "-f", "compose.yaml", "-p", "inferguard",
                    "exec", "-T", service, "python", "-c",
                    f"import os,signal; os.kill(1, signal.{signal})"], check=True, timeout=15)


def identities():
    ids = subprocess.check_output(["docker", "compose", "-f", "compose.yaml", "-p", "inferguard",
                                   "ps", "-q", "worker1", "worker2", "worker3"], text=True).split()
    if len(ids) != 3:
        raise RuntimeError("Expected all three workers")
    return sorted(subprocess.check_output(
        ["docker", "inspect", "--format", "{{.Id}} {{.State.StartedAt}}", *ids],
        text=True).splitlines())


def capacity_drill(controller):
    original = identities()
    target = "worker2:8080"
    drift = 'ALERTS{alertname="WorkerDelayDrift",alertstate="firing",instance="worker2:8080"}'
    rates = "rate(inferguard_completed_total[10s])"
    delay = "inferguard_service_delay_ms"
    wait_for("baseline completion rates", lambda: healthy() and min(query(rates).values()) > 15)
    print("Before drift", query(rates), flush=True)
    lab_signal("worker2", "SIGUSR1")
    try:
        wait_for("slow worker and matching drift alert",
                 lambda: query(drift) and query(delay).get(target) == 160 and query(rates).get(target, 100) < 9)
        print("During drift", query(rates), flush=True)
        report = investigation("drift", controller)
        print(report["controller"], flush=True)
        if "action=reset-delay worker=worker2" not in report["controller"]:
            raise RuntimeError("Expected an in-place repair on worker2")
        wait_for("normal delay, throughput restored and drift alert clear",
                 lambda: query(delay).get(target) == 40 and query(rates).get(target, 0) > 15 and not query(drift))
        print("After repair", query(rates), flush=True)
        if original != identities():
            raise RuntimeError("Worker restarted during in-place repair")
        print("PASS drift corrected without restarting any container", flush=True)
    except BaseException:
        lab_signal("worker2", "SIGUSR2")
        raise

    rejection = "increase(inferguard_rejected_total[10s])"
    lab_signal("traffic", "SIGUSR1")
    try:
        wait_for("fleet queue pressure", lambda: healthy() and sum(v > 0 for v in query(rejection).values()) >= 2)
        print("Rejections over 10 seconds", query(rejection), flush=True)
        if investigation("saturation")["plan"]:
            raise RuntimeError("Saturation must not authorize a restart")
        result = subprocess.run([controller, "--apply"], capture_output=True, text=True, timeout=25)
        print(result.stderr, flush=True)
        if result.returncode or "fleet saturation" not in result.stderr or "action=" in result.stderr:
            raise RuntimeError("Expected capacity review with no write")
        if original != identities() or query(delay) != {f"worker{i}:8080": 40 for i in range(1, 4)}:
            raise RuntimeError("Worker changed under load")
        print("PASS fleet pressure reported without worker changes", flush=True)
    finally:
        lab_signal("traffic", "SIGUSR2")
    wait_for("queues accepting jobs again", lambda: healthy() and query(rejection) ==
             {f"worker{i}:8080": 0 for i in range(1, 4)})


if __name__ == "__main__":
    subprocess.run(["bash", "build-model.sh"], check=True)
    subprocess.run(["go", "test", "-v", "controller.go", "controller_test.go"], check=True)
    with tempfile.TemporaryDirectory() as directory:
        binary = str(Path(directory) / "controller")
        subprocess.run(["go", "build", "-o", binary, "controller.go"], check=True)
        drill(binary)
        capacity_drill(binary)
