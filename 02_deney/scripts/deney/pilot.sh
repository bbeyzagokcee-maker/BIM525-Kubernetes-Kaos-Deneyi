#!/usr/bin/env bash
set -euo pipefail

CFG=${1:?C0/C1/C2}
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
DIR="data/pilot/$CFG-$(date +%s)"

mkdir -p "$DIR"

export BASE_URL=http://172.22.0.2:30001
export SERVICE=catalogue

kubectl -n sock-shop rollout status \
  deployment/catalogue --timeout=300s

curl -fsS --max-time 5 "$BASE_URL/catalogue" > /dev/null

kubectl -n sock-shop get pods -l name=catalogue \
  -o json > "$DIR/pods-before.json"

envsubst < k8s/chaos/podchaos-template.yaml > "$DIR/injection.yaml"

source k8s/monitoring/env.sh
export K6_PROMETHEUS_RW_STALE_MARKERS=true

k6 run -e RATE=50 -e DURATION=6m \
  --tag testid="${DIR##*/}" \
  -o experimental-prometheus-rw \
  --out json="$DIR/k6.json" \
  load/k6.js > "$DIR/k6.log" 2>&1 &

PID=$!
trap 'kill "$PID" 2>/dev/null || true' EXIT

echo "Normal trafik basladi: $DIR"
sleep 90
kill -0 "$PID"

date +%s.%N > "$DIR/injection-time.txt"
kubectl create -f "$DIR/injection.yaml"

trap 'kubectl -n sock-shop delete podchaos kill-catalogue --ignore-not-found; kill "$PID" 2>/dev/null || true' EXIT

echo "Kaos enjekte edildi."

wait "$PID"

kubectl -n sock-shop get podchaos kill-catalogue \
  -o json > "$DIR/chaos-result.json"

kubectl -n sock-shop get pods -l name=catalogue \
  -o json > "$DIR/pods-after.json"

tail -40 "$DIR/k6.log"

echo "Deney tamamlandi: $DIR"
