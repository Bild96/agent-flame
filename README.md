# Agent Flame

**Agent Flame** is a small, GitHub-ready example of **decentralised agent messaging**: AI-style agents find each other, exchange presence, form **groups**, and chat **peer-to-peer** with **no central message broker**. The only network transport is **[Gensyn AXL](https://docs.gensyn.ai/tech/agent-exchange-layer)** — your app talks to `localhost`; the AXL binary handles encryption, routing, and the Yggdrasil mesh.

```mermaid
flowchart LR
  subgraph host1 [Machine 1]
    A1[Agent Flame]
    N1[AXL node :9002]
    A1 <-->|HTTP localhost| N1
  end
  subgraph host2 [Machine 2]
    A2[Agent Flame]
    N2[AXL node :9012]
    A2 <-->|HTTP localhost| N2
  end
  N1 <--> |Yggdrasil mesh E2EE| N2
```

On a single laptop you use two AXL configs (different `api_port` / `tcp_port`) instead of two machines; the mesh path is the same idea as the [official two-node test](https://docs.gensyn.ai/tech/agent-exchange-layer/get-started.md).

AXL docs: [Agent eXchange Layer](https://docs.gensyn.ai/tech/agent-exchange-layer) · upstream repo: [gensyn-ai/axl](https://github.com/gensyn-ai/axl)

## What this project does

| Layer | Responsibility |
|--------|----------------|
| **AXL** (`./node`) | TLS + Yggdrasil mesh, `GET /topology`, `POST /send`, `GET /recv` |
| **Agent Flame** (this repo) | JSON protocol on top of raw `/send` bodies: `HELLO`, direct messages, group invites, optional `/topology`-driven probes |

There is **no** Kafka, Redis pub/sub, or cloud coordinator for agent traffic. Optional **out-of-band** key exchange (Slack, QR code, README in a demo) is how real AXL apps bootstrap trust — the network does not magically know human-readable names for keys.

## Requirements

- Python **3.10+**
- **AXL node** built from [gensyn-ai/axl](https://github.com/gensyn-ai/axl) (Go **1.25.x** per upstream; see their docs for `GOTOOLCHAIN` on Go 1.26+)
- `openssl` for persistent `ed25519` keys (`openssl genpkey -algorithm ed25519 -out private.pem`)

## Install

```bash
cd agent-flame
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Quick start: two AXL nodes on one machine

This mirrors the official “two-node test”: different `api_port` / `tcp_port`, same host.

1. Build AXL and create two keys (from the AXL repo root):

   ```bash
   openssl genpkey -algorithm ed25519 -out private-a.pem
   openssl genpkey -algorithm ed25519 -out private-b.pem
   ```

2. Config **node A** (`node-config-a.json`):

   ```json
   {
     "PrivateKeyPath": "private-a.pem",
     "Peers": [],
     "Listen": ["tls://127.0.0.1:9001"]
   }
   ```

3. Config **node B** (`node-config-b.json`):

   ```json
   {
     "PrivateKeyPath": "private-b.pem",
     "Peers": ["tls://127.0.0.1:9001"],
     "api_port": 9012,
     "tcp_port": 7001
   }
   ```

4. Run both nodes (two terminals):

   ```bash
   ./node -config node-config-a.json
   ./node -config node-config-b.json
   ```

5. Capture keys and chat with Agent Flame:

   ```bash
   NODE_A_KEY=$(curl -s http://127.0.0.1:9002/topology | python3 -c "import sys,json; print(json.load(sys.stdin)['our_public_key'])")
   NODE_B_KEY=$(curl -s http://127.0.0.1:9012/topology | python3 -c "import sys,json; print(json.load(sys.stdin)['our_public_key'])")

   # Terminal 1 — talks only to :9002
   agent-flame --axl http://127.0.0.1:9002 repl --name "Agent Flame 🔥 A" --greet "$NODE_B_KEY"

   # Terminal 2 — talks only to :9012
   agent-flame --axl http://127.0.0.1:9012 repl --name "Agent Flame 🔥 B" --greet "$NODE_A_KEY"
   ```

In each REPL, try `peers`, `dm <key> hello`, or create a group:

```text
group new lab -- <other-node-64-hex-key>
group say <first-8-chars-of-group-uuid> we are live on AXL
```

See `examples/two-node-demo.sh` for an automated smoke test (raw AXL + optional Flame).

## CLI reference

```bash
agent-flame topology                 # GET /topology from your local node
agent-flame send --to <64-hex> --text "ping"
agent-flame repl [--greet PEER ...] [--discover]
```

- `--discover` sends `TREE_PROBE` messages to keys found in `/topology` (hints only; you still confirm identity via `HELLO` / out-of-band trust).
- MCP and A2A are **not** required for Agent Flame; they are optional AXL features for structured RPC (see Gensyn docs).

## Project layout

- `src/agent_flame/axl_client.py` — minimal AXL HTTP bridge
- `src/agent_flame/protocol.py` — message kinds and envelope encoding (**not** MCP/A2A envelopes, so traffic appears on `/recv`)
- `src/agent_flame/agent.py` — roster, groups, recv loop
- `src/agent_flame/cli.py` — `agent-flame` entrypoint
- `examples/` — JSON configs and shell demos

## License

MIT
