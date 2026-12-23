#!/usr/bin/env bash
# Re-push correct K3S_URL/K3S_TOKEN into all worker VMs and restart agents.
set -uo pipefail
export PATH="/c/Program Files/Multipass/bin:$PATH"

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
# normalize line endings just in case
sed -i 's/\r$//' "${ROOT}/cluster.env"
# shellcheck disable=SC1090
source "${ROOT}/cluster.env"

: "${SERVER_IP:?SERVER_IP not set}"
: "${CLUSTER_TOKEN:?CLUSTER_TOKEN not set}"

echo "SERVER_IP=${SERVER_IP}  TOKEN_LEN=${#CLUSTER_TOKEN}"

for vm in ts-node-cpu-1 ts-node-cpu-2 ts-node-io-1 ts-node-mem-1; do
    echo "=== ${vm} ==="
    if ! multipass info "${vm}" >/dev/null 2>&1; then
        echo "  (not present, skipping)"
        continue
    fi
    multipass exec "${vm}" -- sudo bash -c "cat > /etc/systemd/system/k3s-agent.service.env <<EOF
K3S_URL=https://${SERVER_IP}:6443
K3S_TOKEN=${CLUSTER_TOKEN}
EOF
systemctl daemon-reload
systemctl restart k3s-agent
sleep 4
systemctl is-active k3s-agent || true
echo '--- env file: ---'
cat /etc/systemd/system/k3s-agent.service.env"
done
