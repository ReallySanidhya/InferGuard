"""Exercise only the InferGuard Compose project launched for this test."""
import json
import subprocess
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


if __name__ == "__main__":
    alert = 'ALERTS{alertname="WorkerUnavailable",alertstate="firing",instance="worker3:8080"}'
    wait_for("three workers processing jobs", healthy)
    wait_for("Grafana dashboard and six queries", dashboard)
    try:
        subprocess.run(["docker", "compose", "stop", "worker3"], check=True)
        wait_for("worker 3 alert", lambda: query(alert))
        assert query('up{job="inferguard"}') == {"worker1:8080": 1, "worker2:8080": 1, "worker3:8080": 0}
    finally:
        subprocess.run(["docker", "compose", "start", "worker3"], check=True)
    wait_for("processing resumed and alert cleared", lambda: healthy() and not query(alert))
