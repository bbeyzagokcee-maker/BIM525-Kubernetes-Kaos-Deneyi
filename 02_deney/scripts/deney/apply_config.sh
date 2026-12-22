#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

CFG=${1:?C0/C1/C2}

case "$CFG" in
  C0|C1|C2) ;;
  *) echo "Gecersiz konfigurasyon"; exit 1 ;;
esac

K=(kubectl --context kind-sre-lab -n sock-shop)

ACTIVE=$("${K[@]}" get podchaos,chaosengine -o name)

if [[ -n "$ACTIVE" ]]; then
  echo "Aktif kaos kaynagi var. Islem durduruldu."
  exit 1
fi

export SERVICE=catalogue

PATCH=$(python - "$CFG" <<'PY'
import json
import sys
from pathlib import Path

cfg = sys.argv[1]
spec = json.loads(
    Path(f"k8s/baseline/catalogue-{cfg}.json").read_text()
)

print(json.dumps([
    {
        "op": "replace",
        "path": "/spec/template",
        "value": spec["template"]
    },
    {
        "op": "replace",
        "path": "/spec/replicas",
        "value": spec["replicas"]
    }
]))
PY
)

"${K[@]}" patch deployment catalogue \
  --type=json -p "$PATCH"

if [[ "$CFG" == "C2" ]]; then
  envsubst '${SERVICE}' < k8s/c2-ha.yaml | \
    "${K[@]}" apply -f -
else
  "${K[@]}" delete pdb pdb-catalogue \
    --ignore-not-found
fi

"${K[@]}" rollout status deployment/catalogue \
  --timeout=600s

"${K[@]}" get pods -l name=catalogue -o wide

echo "$CFG konfigurasyonu uygulandi."
