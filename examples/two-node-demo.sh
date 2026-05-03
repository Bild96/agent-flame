#!/usr/bin/env bash
# Smoke test: two AXL nodes on one host (hub on 9001, B peers to A).
# Prereqs: AXL `node` binary and keys in the current working directory:
#   private-a.pem, private-b.pem
# Run from a directory where those PEMs exist (copy or symlink from this repo's examples/).

set -euo pipefail

AXL_NODE="${AXL_NODE:-./node}"
CFG_A="${CFG_A:-examples/node-config-A.json}"
CFG_B="${CFG_B:-examples/node-config-B.json}"

if [[ ! -e "$AXL_NODE" ]]; then
  echo "Set AXL_NODE to your AXL binary path (built from https://github.com/gensyn-ai/axl)." >&2
  exit 1
fi

echo "Starting node A (api :9002)..."
"$AXL_NODE" -config "$CFG_A" &
PID_A=$!
sleep 2

echo "Starting node B (api :9012)..."
"$AXL_NODE" -config "$CFG_B" &
PID_B=$!
sleep 2

cleanup() {
  kill "$PID_B" "$PID_A" 2>/dev/null || true
}
trap cleanup EXIT

NODE_A_KEY=$(curl -s http://127.0.0.1:9002/topology | python3 -c "import sys,json; print(json.load(sys.stdin)['our_public_key'])")
NODE_B_KEY=$(curl -s http://127.0.0.1:9012/topology | python3 -c "import sys,json; print(json.load(sys.stdin)['our_public_key'])")

echo "A key: $NODE_A_KEY"
echo "B key: $NODE_B_KEY"

echo "Sending raw bytes B → A via AXL..."
curl -fsS -X POST "http://127.0.0.1:9012/send" \
  -H "X-Destination-Peer-Id: $NODE_A_KEY" \
  --data-binary "hello from B over AXL"

sleep 1
echo "Recv on A:"
curl -fsS -v "http://127.0.0.1:9002/recv" 2>&1 | tail -n 20

echo ""
echo "OK: two-node AXL path works. Run Agent Flame:"
echo "  agent-flame --axl http://127.0.0.1:9002 repl --name 'Agent A' --greet $NODE_B_KEY"
echo "  agent-flame --axl http://127.0.0.1:9012 repl --name 'Agent B' --greet $NODE_A_KEY"
