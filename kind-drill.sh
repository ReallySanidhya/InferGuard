#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for tool in docker kind kubectl python3 curl go; do command -v "$tool" >/dev/null; done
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
bash build-model.sh
docker run --rm inferguard-model:ci python -c 'from model_lab import Decoder; print("Warmup token IDs", list(Decoder().tokens("The sky is blue because")))'
kind create cluster --name "$cluster" --wait 120s
trap cleanup EXIT
kubectl create namespace argo
kubectl apply --server-side -n argo -f "$work/argo.yaml"
kind load docker-image "$image" inferguard-model:ci --name "$cluster"
kubectl -n argo rollout status deployment/workflow-controller --timeout=180s
go test -v controller.go controller_test.go argo_test.go
IG_EPHEMERAL_CLUSTER=yes python3 kube_lab.py
