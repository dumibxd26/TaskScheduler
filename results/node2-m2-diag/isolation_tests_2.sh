#!/usr/bin/env bash
# Follow-up: is the slow mode a small receive window caused by urlretrieve's 8 KiB reads?
set -uo pipefail
cd "$(dirname "$0")/../.."
REPS=${REPS:-5}
CORE2_IP=$(kubectl get node ts-node-core-2 -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
EDGE1_IP=$(kubectl get node ts-node-edge-1 -o jsonpath='{.status.addresses[?(@.type=="InternalIP")].address}')
URL="http://$CORE2_IP:8080/_diag96.bin"
trap 'kubectl delete pod -l diag=transfer --ignore-not-found --wait=false >/dev/null 2>&1' EXIT
docker exec ts-cluster-worker2 sh -c 'head -c 100663296 /dev/urandom > /var/lib/ts-data/_diag96.bin'

run_pod() {  # label node code
  local name="diag-$1-$RANDOM"
  kubectl run "$name" -l diag=transfer --restart=Never --image=ts-task-cpu:v1 --overrides="$(jq -nc \
    --arg n "$name" --arg node "$2" --arg code "$3" \
    '{spec:{nodeName:$node,containers:[{name:$n,image:"ts-task-cpu:v1",imagePullPolicy:"Never",
      resources:{requests:{cpu:"500m"},limits:{cpu:"500m"}},command:["python3","-c",$code]}]}}')" >/dev/null
  if [[ "$1" == *ss* ]]; then
    sleep 6
    echo "  sender ss during $1:"
    docker exec ts-cluster-worker2 ss -tin dst "$EDGE1_IP" | grep -oE '(rtt:[^ ]+|cwnd:[0-9]+|rcv_space:[0-9]+|snd_wnd:[0-9]+|delivery_rate [^ ]+|busy:[^ ]+|rwnd_limited:[^ ]+|sndbuf_limited:[^ ]+)' | tr '\n' ' '; echo
  fi
  kubectl wait --for=jsonpath='{.status.phase}'=Succeeded "pod/$name" --timeout=300s >/dev/null \
    && echo "$1 $2 $(kubectl logs "$name")s" || echo "$1 $2 FAILED"
  kubectl delete pod "$name" --wait=false >/dev/null
}

RETRIEVE="import time,urllib.request as u
t=time.perf_counter(); u.urlretrieve('$URL','/tmp/x'); print(round(time.perf_counter()-t,2))"
CHUNKED="import time,urllib.request as u
t=time.perf_counter(); r=u.urlopen('$URL')
with open('/tmp/x','wb') as f:
    while True:
        b=r.read(1<<20)
        if not b: break
        f.write(b)
print(round(time.perf_counter()-t,2))"
SMALLDISCARD="import time,urllib.request as u
t=time.perf_counter(); r=u.urlopen('$URL')
while r.read(8192): pass
print(round(time.perf_counter()-t,2))"

echo "URL $URL  $(date -u +%FT%TZ)"
for i in $(seq "$REPS"); do
  echo "--- repetition $i"
  run_pod g1-retrieve-8k-file ts-node-edge-1 "$RETRIEVE"
  run_pod g2-chunked-1m-file ts-node-edge-1 "$CHUNKED"
  run_pod g3-8k-discard ts-node-edge-1 "$SMALLDISCARD"
done
echo "--- sender TCP state during transfers"
run_pod g1ss-retrieve-8k-file ts-node-edge-1 "$RETRIEVE"
run_pod g2ss-chunked-1m-file ts-node-edge-1 "$CHUNKED"
docker exec ts-cluster-worker2 rm -f /var/lib/ts-data/_diag96.bin
echo "done $(date -u +%FT%TZ)"
