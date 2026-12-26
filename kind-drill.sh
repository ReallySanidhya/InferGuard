#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for tool in docker kind kubectl python3 curl; do command -v "$tool" >/dev/null; done
cluster=inferguard-ci
existing=$(kind get clusters)
if grep -Fxq "$cluster" <<<"$existing"; then
  echo "Cluster $cluster exists, refusing to reuse it" >&2
  exit 1
fi
work=$(mktemp -d)
export KUBECONFIG="$work/config"
version=v3.7.12
image=inferguard-lab:ci
cleanup() {
  result=$?
  trap - EXIT
  set +e
  if [ "$result" -ne 0 ]; then
    kubectl -n argo get workflows,pods -o wide
    kubectl -n argo get events --sort-by=.lastTimestamp | tail -30
    kubectl -n argo logs deployment/workflow-controller --tail=25
    for pod in $(kubectl -n argo get pods -l workflows.argoproj.io/workflow -o name); do
      kubectl -n argo logs "$pod" -c main --tail=15
    done
  fi
  kind delete cluster --name "$cluster"
  rm -rf "$work"
  exit "$result"
}
curl -fLsS --retry 3 "https://github.com/argoproj/argo-workflows/releases/download/$version/install.yaml" -o "$work/argo.yaml"
docker build -t "$image" .
kind create cluster --name "$cluster" --wait 120s
trap cleanup EXIT
kubectl create namespace argo
kubectl apply --server-side -n argo -f "$work/argo.yaml"
kind load docker-image "$image" --name "$cluster"
kubectl -n argo rollout status deployment/workflow-controller --timeout=180s
IG_EPHEMERAL_CLUSTER=yes python3 kube_lab.py
