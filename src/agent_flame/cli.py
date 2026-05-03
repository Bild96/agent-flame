"""CLI: `agent-flame` talks to AXL on localhost (or another bridge URL)."""

from __future__ import annotations

import argparse
import json
import sys

import httpx

from agent_flame import __version__
from agent_flame.agent import FlameAgent
from agent_flame.axl_client import AxlClient
from agent_flame.protocol import normalize_peer_key


def _cmd_topology(args: argparse.Namespace) -> int:
    with AxlClient(args.axl) as axl:
        print(json.dumps(axl.topology(), indent=2))
    return 0


def _cmd_send(args: argparse.Namespace) -> int:
    from agent_flame.protocol import FlameKind, encode_envelope

    with AxlClient(args.axl) as axl:
        body = encode_envelope(
            FlameKind.DIRECT,
            {"text": args.text, "from": "agent-flame-cli"},
        )
        axl.send_bytes(args.to, body)
    return 0


def _cmd_repl(args: argparse.Namespace) -> int:
    axl_url: str = args.axl
    agent_name: str = args.name
    greet: list[str] = list(args.greet or [])
    discover: bool = bool(args.discover)
    with AxlClient(axl_url) as axl:
        agent = FlameAgent(agent_name=agent_name, axl=axl, on_event=lambda m: print(m, flush=True))
        agent.start_background()
        print(f"Agent Flame 🔥  {agent_name}", flush=True)
        print(f"AXL bridge: {axl_url}", flush=True)
        print(f"Your public key: {agent.our_public_key}", flush=True)
        for g in greet:
            agent.say_hello(g)
        if discover:
            agent.probe_tree_peers()

        print(
            "Commands: help | peers | groups | topology | greet <key> | dm <key> <msg> | "
            "group new <name> -- <key> [<key>...] | group say <id-prefix> <msg> | "
            "discover | quit",
            flush=True,
        )
        try:
            while True:
                line = input("flame> ").strip()
                if not line:
                    continue
                parts = line.split()
                cmd = parts[0].lower()
                if cmd in ("quit", "exit", "q"):
                    agent.stop()
                    return 0
                if cmd == "help":
                    print(
                        "No central chat server: every line uses AXL /send to a peer id (64 hex).\n"
                        "Exchange keys out-of-band (Slack, QR, etc.); optional `discover` uses "
                        "/topology hints only.\n"
                        "Docs: https://docs.gensyn.ai/tech/agent-exchange-layer",
                        flush=True,
                    )
                elif cmd == "peers":
                    for k, p in agent.peers.items():
                        print(f"  {p.agent_name:24}  {k}", flush=True)
                elif cmd == "groups":
                    for g in agent.groups.values():
                        print(f"  {g.name:20}  {g.group_id}  members={len(g.members)}", flush=True)
                elif cmd == "topology":
                    print(json.dumps(agent.axl.topology(), indent=2), flush=True)
                elif cmd == "greet" and len(parts) >= 2:
                    agent.say_hello(parts[1])
                elif cmd == "dm" and len(parts) >= 3:
                    agent.send_direct_text(parts[1], line.split(maxsplit=2)[2])
                elif cmd == "group" and len(parts) >= 2 and parts[1] == "new":
                    # group new MySquad -- key1 key2
                    try:
                        sep = parts.index("--")
                    except ValueError:
                        print("usage: group new <name> -- <peer> [<peer>...]", flush=True)
                        continue
                    name = " ".join(parts[2:sep]) if sep > 2 else "untitled"
                    keys = parts[sep + 1 :]
                    if not keys:
                        print("need at least one other peer key after --", flush=True)
                        continue
                    agent.create_group(name, keys)
                elif cmd == "group" and len(parts) >= 4 and parts[1] == "say":
                    gid_prefix = parts[2]
                    msg = line.split(maxsplit=3)[3]
                    try:
                        agent.broadcast_group(gid_prefix, msg)
                    except KeyError as e:
                        print(f"group error: {e}", flush=True)
                elif cmd == "discover":
                    agent.probe_tree_peers()
                else:
                    print("unknown command; try help", flush=True)
        except (EOFError, KeyboardInterrupt):
            agent.stop()
            print("", flush=True)
            return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-flame",
        description="Agent Flame 🔥 — decentralised agent messaging via Gensyn AXL (localhost HTTP bridge).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument(
        "--axl",
        default="http://127.0.0.1:9002",
        help="Base URL of your local AXL node API (default: %(default)s)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    t = sub.add_parser("topology", help="Print AXL GET /topology JSON")
    t.set_defaults(_fn=_cmd_topology)

    s = sub.add_parser("send", help="Send one DIRECT flame message (for scripting)")
    s.add_argument("--to", required=True, help="Destination peer id (64 hex)")
    s.add_argument("--text", required=True)
    s.set_defaults(_fn=_cmd_send)

    r = sub.add_parser("repl", help="Interactive shell (recv loop + commands)")
    r.add_argument("--name", default="Agent Flame 🔥", help="Display name in HELLO payloads")
    r.add_argument(
        "--greet",
        action="append",
        default=[],
        metavar="PEER",
        help="Peer id to HELLO on startup (repeatable)",
    )
    r.add_argument(
        "--discover",
        action="store_true",
        help="On startup, TREE_PROBE keys visible in /topology (best-effort)",
    )
    r.set_defaults(_fn=_cmd_repl)

    return p


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    for g in getattr(args, "greet", []) or []:
        normalize_peer_key(g)
    fn = args._fn
    try:
        raise SystemExit(fn(args))
    except httpx.ConnectError as exc:
        print(
            f"Cannot reach AXL at {args.axl} ({exc}). "
            "Start the AXL node first; see https://docs.gensyn.ai/tech/agent-exchange-layer/get-started.md",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc


if __name__ == "__main__":
    main()
