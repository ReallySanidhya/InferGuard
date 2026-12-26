"""Exercise only the InferGuard Compose project launched for this test."""
import json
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
    return len(board["panels"]) == 6 and all(
        read(base+urlencode({"query": p["targets"][0]["expr"]}))["data"]["result"]
        for p in board["panels"])


def compose(action):
    subprocess.run(["docker", "compose", "-f", "compose.yaml", "-p", "inferguard",
                    action, "worker3"], check=True, timeout=30)


def drill(controller):
    alert = 'ALERTS{alertname="WorkerUnavailable",alertstate="firing",instance="worker3:8080"}'
    wait_for("three workers processing jobs", healthy)
    wait_for("Grafana dashboard and six queries", dashboard)

    # A missed scrape alone does not justify starting a container.
    compose("pause")
    try:
        wait_for("paused worker firing alert", lambda: query(alert))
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


if __name__ == "__main__":
    subprocess.run(["go", "test", "-v", "controller.go", "controller_test.go"], check=True)
    with tempfile.TemporaryDirectory() as directory:
        binary = str(Path(directory) / "controller")
        subprocess.run(["go", "build", "-o", binary, "controller.go"], check=True)
        drill(binary)
