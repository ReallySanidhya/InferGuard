"""Operations run inside Argo task pods, using the worker's Python image."""
import json
import ssl
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

from worker import process

TOKEN = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = "https://kubernetes.default.svc/api/v1/namespaces/argo/services/ig-live"


def service(patch=None):
    request = Request(API, method="PATCH" if patch else "GET",
                      data=json.dumps(patch).encode() if patch else None,
                      headers={"Authorization": "Bearer " + (TOKEN / "token").read_text().strip(),
                               "Content-Type": "application/json-patch+json"})
    with urlopen(request, context=ssl.create_default_context(cafile=str(TOKEN / "ca.crt")),
                 timeout=5) as response:
        return json.load(response)


def switch(expected, destination):
    current = service()
    selector = current["spec"]["selector"]
    if selector == {"revision": destination}:
        return
    if selector != {"revision": expected}:
        raise RuntimeError(f"Refusing to replace unexpected selector {selector}")
    service([
        {"op": "test", "path": "/metadata/resourceVersion", "value": current["metadata"]["resourceVersion"]},
        {"op": "test", "path": "/spec/selector", "value": selector},
        {"op": "replace", "path": "/spec/selector", "value": {"revision": destination}},
    ])
    print(f"Routed ig-live from {expected} to {destination}", flush=True)


def fetch(name, path, data=None):
    with urlopen(f"http://ig-{name}:8080/{path}", data, timeout=3) as response:
        return response.read().decode().strip()


def verify(revision):
    # Wait for the Service data plane, not just an API acknowledgement.
    for _ in range(30):
        try:
            if fetch("live", "revision") == revision:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError(f"ig-live did not converge to {revision}")
    for job in (17, 47, 93):
        result = int(fetch("live", "jobs", str(job).encode()))
        if result != process(job):
            raise RuntimeError(f"incorrect result from {revision} for job {job}")
    print(f"PASS ig-live serves {revision} with three correct job results", flush=True)


def run(action, revision):
    if revision not in {"broken", "candidate"}:
        raise ValueError(revision)
    if action == "baseline":
        if service()["spec"]["selector"] != {"revision": "stable"}:
            raise RuntimeError("Expected a stable starting route")
        verify("stable")
    elif action == "readiness":
        if fetch(revision, "health") != "ok" or fetch(revision, "revision") != revision:
            raise RuntimeError("Candidate readiness check failed")
    elif action == "promote":
        switch("stable", revision)
    elif action == "verify":
        verify(revision)
    elif action == "rollback":
        switch(revision, "stable")
        verify("stable")
    else:
        raise ValueError(action)


if __name__ == "__main__":
    run(*sys.argv[1:])
