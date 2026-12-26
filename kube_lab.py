"""Generate and execute two Argo DAGs in a private, disposable Kind cluster."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from graphlib import TopologicalSorter

IMAGE = "inferguard-lab:ci"
GRAPH = {"verify": ["promote"], "promote": ["baseline", "readiness"],
         "baseline": [], "readiness": []}
# Expose revision identity only on the test fixture. One revision lies about job results.
ENTRY = """
import os
import worker
if os.environ["REVISION"] == "broken":
    worker.process = lambda job: -1
import service
original = service.Handler.do_GET
def route(self):
    if self.path == "/revision":
        self.reply(200, os.environ["REVISION"])
    else:
        original(self)
service.Handler.do_GET = route
import model_lab
model_lab.attach(service.Handler)
with service.ThreadingHTTPServer(("0.0.0.0", 8080), service.Handler) as server:
    server.worker = service.Lane()
    server.serve_forever()
"""


def tasks(graph):
    unknown = {dep for deps in graph.values() for dep in deps} - graph.keys()
    if unknown:
        raise ValueError(f"Unknown dependencies: {sorted(unknown)}")
    return [{"name": name, "template": name, "dependencies": graph[name]}
            for name in TopologicalSorter(graph).static_order()]


def manifest(revision):
    if revision not in ("broken", "candidate"):
        raise ValueError(revision)
    code = Path(__file__).with_name("kube_step.py").read_text()
    templates = [{"name": "recover", "dag": {"tasks": tasks(GRAPH)}},
                 {"name": "finish", "steps": [[{"name": "restore", "template": "rollback",
                                                "when": "{{workflow.status}} != Succeeded"}]]}]
    for action in [*GRAPH, "rollback"]:
        templates.append({"name": action, "container": {
            "image": IMAGE, "imagePullPolicy": "Never", "command": ["python", "-c"],
            "args": [code, action, revision]}})
    return {"apiVersion": "argoproj.io/v1alpha1", "kind": "Workflow",
            "metadata": {"name": "ig-" + revision},
            "spec": {"entrypoint": "recover", "onExit": "finish",
                     "serviceAccountName": "ig-recovery", "templates": templates}}


def resources():
    rb = "rbac.authorization.k8s.io/v1"
    name = {"name": "ig-recovery"}
    yield {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": name}
    yield {"apiVersion": rb, "kind": "Role", "metadata": name,
           "rules": [{"apiGroups": [""], "resources": ["services"], "resourceNames": ["ig-live"],
                      "verbs": ["get", "patch"]},
                     {"apiGroups": ["argoproj.io"], "resources": ["workflowtaskresults"],
                      "verbs": ["create", "patch"]}]}
    yield {"apiVersion": rb, "kind": "RoleBinding", "metadata": name,
           "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", **name},
           "subjects": [{"kind": "ServiceAccount", "namespace": "argo", **name}]}
    for rev in ("stable", "broken", "candidate", "live"):
        meta = {"name": "ig-" + rev}
        labels = {"revision": rev if rev != "live" else "stable"}
        yield {"apiVersion": "v1", "kind": "Service", "metadata": meta,
               "spec": {"selector": labels, "ports": [{"port": 8080}]}}
        if rev == "live":
            continue
        pod = {"automountServiceAccountToken": False, "containers": [{
            "name": "worker", "image": "inferguard-model:ci", "imagePullPolicy": "Never",
            "command": ["python", "-c", ENTRY], "env": [{"name": "REVISION", "value": rev}],
            "readinessProbe": {"httpGet": {"path": "/health", "port": 8080}, "periodSeconds": 2}}]}
        yield {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": meta,
               "spec": {"replicas": 1, "selector": {"matchLabels": labels},
                        "template": {"metadata": {"labels": labels}, "spec": pod}}}


def kubectl(*args, resource=None):
    return subprocess.check_output(["kubectl", "--context", "kind-inferguard-ci", "-n", "argo", *args],
                                   input=json.dumps(resource) if resource else None, text=True, timeout=150)


def experiment(rev):
    name = "ig-" + rev
    kubectl("create", "-f", "-", resource=manifest(rev))
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        status = json.loads(kubectl("get", "workflow", name, "-o", "json")).get("status", {})
        if status.get("phase") in ("Failed", "Succeeded", "Error"):
            break
        time.sleep(3)
    else:
        raise TimeoutError(name)
    phases = {n["templateName"]: n["phase"] for n in status.get("nodes", {}).values()
              if n["type"] == "Pod" and "templateName" in n}
    print(name, status["phase"], phases, status.get("message", ""), flush=True)
    expected = {task: "Succeeded" for task in GRAPH}
    if rev == "broken":
        expected.update(verify="Failed", rollback="Succeeded")
    if phases != expected or status["phase"] != ("Failed" if rev == "broken" else "Succeeded"):
        raise RuntimeError("Unexpected workflow outcome")
    if rev == "broken":
        # Resolve the actual pod name across Argo pod naming schemes.
        pods = json.loads(kubectl("get", "pods", "-l", "workflows.argoproj.io/workflow=" + name,
                                  "-o", "json"))["items"]
        failed = [p["metadata"]["name"] for p in pods if p["status"]["phase"] == "Failed"]
        if len(failed) != 1 or "incorrect result from broken for job 17" not in kubectl("logs", failed[0], "-c", "main"):
            raise RuntimeError("Workflow did not fail for the expected incorrect job result")
        print("PASS verified the incorrect result was the cause of rollback", flush=True)
    destination = "stable" if rev == "broken" else rev
    selected = json.loads(kubectl("get", "service", "ig-live", "-o", "json"))["spec"]["selector"]
    if selected != {"revision": destination}:
        raise RuntimeError("Incorrect final route")
    code = Path(__file__).with_name("kube_step.py").read_text().split('if __name__ ==')[0]
    print(kubectl("exec", "deployment/ig-stable", "--", "python", "-c",
                  code + f"\nverify({destination!r})"), flush=True)


def recovery_manifest():
    plan = {"check": [], "restore": ["check"], "validate": ["restore"]}
    code = Path(__file__).with_name("kube_step.py").read_text().split('if __name__ ==')[0]
    code += """
from model_lab import probe, sample
if sys.argv[1] == "check":
    if probe() != dict(live="candidate", failures=2, fallback="stable", tokens=8):
        raise RuntimeError("Model outage no longer confirmed")
elif sys.argv[1] == "restore":
    switch("candidate", "stable")
elif sys.argv[1] == "validate":
    verify("stable")
    for i in range(3):
        if sample("live", i)["revision"] != "stable":
            raise RuntimeError("Wrong model revision")
"""
    templates = [{"name": "recover", "dag": {"tasks": tasks(plan)}}]
    for action in plan:
        templates.append({"name": action, "container": {
            "image": "inferguard-model:ci", "imagePullPolicy": "Never", "command": ["python", "-c"],
            "args": [code, action]}})
    return {"apiVersion": "argoproj.io/v1alpha1", "kind": "Workflow",
            "metadata": {"name": "ig-model-recovery"},
            "spec": {"entrypoint": "recover", "serviceAccountName": "ig-recovery", "templates": templates}}


def inference_drill():
    def client(*args):
        return json.loads(kubectl("exec", "deployment/ig-stable", "--", "python", "model_lab.py", *args))

    results = client("benchmark")
    summary = results["summary"]
    print("SmolLM2 CPU measurements", json.dumps(summary), flush=True)
    if summary["requests"] != 100 or summary["tokens"] != 800:
        raise RuntimeError("Incomplete benchmark")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
            report.write("### SmolLM2-135M CPU benchmark\n\n100 sequential requests, eight tokens each.\n\n")
            report.write("| Metric | Value |\n|---|---:|\n")
            for key, value in summary.items():
                report.write(f"| {key} | {value} |\n")
    command = ["go", "run", "controller.go", "--argo-lab"]
    def drive(apply):
        subprocess.run(command + (["--apply"] if apply else []), check=True, timeout=120)

    def check_absent():
        if kubectl("get", "workflow", "ig-model-recovery", "--ignore-not-found", "-o", "name").strip():
            raise RuntimeError("Unnecessary workflow submission")

    drive(True)
    check_absent()
    kubectl("exec", "deployment/ig-candidate", "--", "python", "-c",
            "import os,signal; os.kill(1, signal.SIGUSR1)")
    drive(False)
    check_absent()
    start = time.monotonic()
    drive(True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        status = json.loads(kubectl("get", "workflow", "ig-model-recovery", "-o", "json")).get("status", {})
        if status.get("phase") in ("Failed", "Error"):
            raise RuntimeError(status.get("message", "Recovery failed"))
        if status.get("phase") == "Succeeded":
            break
        time.sleep(3)
    else:
        raise TimeoutError("Model recovery")
    if client("probe") != dict(live="stable", failures=0, fallback="stable", tokens=8):
        raise RuntimeError("Model recovery could not be confirmed")
    print(f"PASS Go to Argo model failover verified in {time.monotonic()-start:.2f}s", flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--render-recovery"]:
        print(json.dumps(recovery_manifest()))
        sys.exit(0)
    if os.environ.get("IG_EPHEMERAL_CLUSTER") != "yes":
        raise SystemExit("Use bash kind-drill.sh to create the isolated lab")
    for obj in resources():
        kubectl("create", "-f", "-", resource=obj)
    for revision in ("stable", "broken", "candidate"):
        kubectl("rollout", "status", "deployment/ig-" + revision, "--timeout=120s")
    experiment("broken")
    experiment("candidate")
    inference_drill()
