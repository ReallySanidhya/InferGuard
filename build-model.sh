#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
model=https://huggingface.co/onnx-community/SmolLM2-135M-Instruct-ONNX/resolve/b8a5c0f183b78c55955a5364f610c36668b5e681
mkdir "$work/model"
cp worker.py service.py model_lab.py Model.Dockerfile "$work/model/"
curl -fsSL --retry 3 "$model/onnx/model_quantized.onnx" -o "$work/model/model.onnx"
curl -fsSL --retry 3 "$model/tokenizer.json" -o "$work/model/tokenizer.json"
python3 - "$work/model/model.onnx" <<'VERIFY'
import hashlib, pathlib, sys
if hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest() != "0fab87142e3eb1fcacb881f8282e7473e62ad66920c347b81f088da6fda2da37":
    raise SystemExit("Model checksum mismatch")
VERIFY
docker build -t inferguard-model:ci -f "$work/model/Model.Dockerfile" "$work/model"
