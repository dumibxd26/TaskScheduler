#!/usr/bin/env bash
# Isolation tests for slow core->edge transfers (see TRANSFER_DIAGNOSIS.md).
set -uo pipefail
cd "$(dirname "$0")/../.."
REPS=${REPS:-3}
EDGE1=ts-cluster-worker3
CORE2_IP=$(kubectl get node ts-node-core-2 -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
URL="http://$CORE2_IP:8080/_diag96.bin"

restore() {
  docker update --cpus 0.85 "$EDGE1" >/dev/null
  if ! docker exec "$EDGE1" tc qdisc show dev eth0 | grep -q 'delay 15ms rate 40Mbit'; then
    .venv-node2/bin/python kind_lab.py apply-network edge >/dev/null
  fi
  kubectl delete pod -l diag=transfer --ignore-not-found --wait=false >/dev/null 2>&1
  echo "restore: cpus=$(docker inspect -f '{{.HostConfig.NanoCpus}}' "$EDGE1") qdisc=$(docker exec "$EDGE1" tc qdisc show dev eth0 | tr -s ' ' | cut -c1-60)"
}
trap restore EXIT

docker exec ts-cluster-worker2 sh -c 'head -c 100663296 /dev/urandom > /var/lib/ts-data/_diag96.bin'

pod_json() {  # name node cpu command
  jq -nc --arg n "$1" --arg node "$2" --arg cpu "$3" --arg code "$4" \
    '{spec:{nodeName:$node,containers:[{name:$n,image:"ts-task-cpu:v1",imagePullPolicy:"Never",
      resources:{requests:{cpu:$cpu},limits:{cpu:$cpu}},command:["python3","-c",$code]}]}}'
}

pull_pod() {  # label node cpu sink(file|discard)
  local name="diag-$(echo "$1" | tr "[:upper:]" "[:lower:]")-$RANDOM"
  local code="import time,urllib.request as u
t=time.perf_counter()
if '$4'=='file':
    u.urlretrieve('$URL','/tmp/x')
else:
    r=u.urlopen('$URL')
    while r.read(1<<20): pass
print(round(time.perf_counter()-t,2))"
  kubectl run "$name" -l diag=transfer --restart=Never --image=ts-task-cpu:v1 \
    --overrides="$(pod_json "$name" "$2" "$3" "$code")" >/dev/null
  kubectl wait --for=jsonpath='{.status.phase}'=Succeeded "pod/$name" --timeout=300s >/dev/null \
    && echo "$1 $2 cpu=$3 $4 $(kubectl logs "$name")s" || echo "$1 $2 FAILED"
  kubectl delete pod "$name" --wait=false >/dev/null
}

burner() {  # name node cpu
  kubectl run "$1" -l diag=transfer --restart=Never --image=ts-task-cpu:v1 \
    --overrides="$(pod_json "$1" "$2" "$3" 'while True: pass')" >/dev/null
  kubectl wait --for=condition=Ready "pod/$1" --timeout=120s >/dev/null
}

node_curl() {  # label container
  echo "$1 $2 node-level $(docker exec "$2" curl -s -o /dev/null -w '%{time_total}' "$URL")s"
}

echo "URL $URL  $(date -u +%FT%TZ)"
for i in $(seq "$REPS"); do
  echo "--- repetition $i"
  node_curl A-core ts-cluster-worker
  node_curl A-edge "$EDGE1"
  pull_pod B1 ts-node-edge-1 500m file
  pull_pod B2 ts-node-edge-1 500m discard
  pull_pod B3 ts-node-edge-1 2 file
  pull_pod B4 ts-node-core-1 500m file

  burner diag-burn ts-node-edge-1 500m
  pull_pod C ts-node-edge-1 500m file
  docker stats --no-stream --format 'C-stats {{.Name}} cpu={{.CPUPerc}}' "$EDGE1"
  docker update --cpus 4 "$EDGE1" >/dev/null
  pull_pod D ts-node-edge-1 500m file
  docker update --cpus 0.85 "$EDGE1" >/dev/null
  kubectl delete pod diag-burn --wait=true >/dev/null

  docker exec "$EDGE1" tc qdisc del dev eth0 root
  pull_pod E ts-node-edge-1 500m file
  .venv-node2/bin/python kind_lab.py apply-network edge >/dev/null

  pull_pod F-edge1 ts-node-edge-1 500m file &
  pull_pod F-edge2 ts-node-edge-2 500m file &
  wait
done
docker exec ts-cluster-worker2 rm -f /var/lib/ts-data/_diag96.bin
echo "done $(date -u +%FT%TZ)"
