"""Agent Flame runtime: decode /recv, maintain roster & groups, fan-out over /send."""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from agent_flame.axl_client import AxlClient, ReceivedMessage
from agent_flame.protocol import (
    FlameKind,
    GroupState,
    PeerProfile,
    decode_envelope,
    encode_envelope,
    new_group_id,
    normalize_peer_key,
)
from agent_flame.topology_util import keys_from_topology


class FlameAgent:
    """
    One logical agent (persona) bound to one local AXL node API.
    All inter-agent traffic is AXL /send + /recv — no central broker.
    """

    def __init__(
        self,
        *,
        agent_name: str,
        axl: AxlClient,
        on_event: Callable[[str], None] | None = None,
        recv_poll_s: float = 0.25,
    ) -> None:
        self.agent_name = agent_name
        self.axl = axl
        self._on_event = on_event or (lambda _m: None)
        self._recv_poll_s = recv_poll_s
        self._stop = threading.Event()
        self._q: queue.Queue[str] = queue.Queue()
        self._our_key: str | None = None

        self.peers: dict[str, PeerProfile] = {}
        self.groups: dict[str, GroupState] = {}
        self._auto_hello_sent_to: set[str] = set()

    @property
    def our_public_key(self) -> str:
        if self._our_key is None:
            top = self.axl.topology()
            key = top.get("our_public_key")
            if not isinstance(key, str):
                raise RuntimeError("topology missing our_public_key")
            self._our_key = normalize_peer_key(key)
        return self._our_key

    def refresh_topology_keys(self) -> list[str]:
        top = self.axl.topology()
        return keys_from_topology(top, our_key=self.our_public_key)

    def say_hello(self, destination_peer_hex: str) -> None:
        dest = normalize_peer_key(destination_peer_hex)
        caps = ["chat", "groups", "tree-discovery"]
        payload = {
            "agent_name": self.agent_name,
            "capabilities": caps,
            "groups": list(self.groups.keys()),
        }
        self.axl.send_bytes(dest, encode_envelope(FlameKind.HELLO, payload))
        self._emit(f"→ HELLO to {dest[:12]}… ({self.agent_name})")

    def send_direct_text(self, destination_peer_hex: str, text: str) -> None:
        dest = normalize_peer_key(destination_peer_hex)
        payload = {"text": text, "from": self.agent_name}
        self.axl.send_bytes(dest, encode_envelope(FlameKind.DIRECT, payload))
        self._emit(f"→ direct to {dest[:12]}…: {text}")

    def create_group(self, name: str, invitees: list[str]) -> str:
        gid = new_group_id()
        members = {self.our_public_key, *(normalize_peer_key(p) for p in invitees)}
        self.groups[gid] = GroupState(group_id=gid, name=name, members=members)
        payload_base = {
            "group_id": gid,
            "name": name,
            "from": self.agent_name,
            "members": sorted(members),
        }
        for m in members:
            if m == self.our_public_key:
                continue
            self.axl.send_bytes(m, encode_envelope(FlameKind.GROUP_INVITE, payload_base))
        self._emit(f"group “{name}” ({gid[:8]}…) created; invited {len(members) - 1} peer(s)")
        return gid

    def broadcast_group(self, group_id: str, text: str) -> None:
        gid = group_id.strip()
        group = self.groups.get(gid)
        if group is None:
            # allow prefix match for UX
            matches = [g for g in self.groups if g.startswith(gid)]
            if len(matches) != 1:
                raise KeyError("unknown group id (prefix ambiguous or not found)")
            group = self.groups[matches[0]]
        payload = {"group_id": group.group_id, "text": text, "from": self.agent_name}
        body = encode_envelope(FlameKind.GROUP_MESSAGE, payload)
        for m in group.members:
            if m == self.our_public_key:
                continue
            self.axl.send_bytes(m, body)
        self._emit(f"→ group “{group.name}”: {text}")

    def probe_tree_peers(self, *, limit: int = 8) -> int:
        """Best-effort: ping keys visible in /topology (hints only; identities still verified by HELLO)."""
        candidates = [k for k in self.refresh_topology_keys() if k != self.our_public_key]
        sent = 0
        for k in candidates[:limit]:
            self.axl.send_bytes(
                k,
                encode_envelope(
                    FlameKind.TREE_PROBE,
                    {"agent_name": self.agent_name, "note": "agent-flame tree probe"},
                ),
            )
            sent += 1
        self._emit(f"tree probe sent to {sent} candidate key(s)")
        return sent

    def _emit(self, message: str) -> None:
        self._q.put(message)
        self._on_event(message)

    def _handle_inbound(self, msg: ReceivedMessage) -> None:
        parsed = decode_envelope(msg.body)
        if parsed is None:
            self._emit(f"⚠ non-Flame payload from {msg.from_peer[:12]}… ({len(msg.body)} bytes)")
            return
        kind, payload = parsed
        if kind == FlameKind.HELLO:
            name = str(payload.get("agent_name") or "unknown")
            caps = payload.get("capabilities") if isinstance(payload.get("capabilities"), list) else []
            groups = payload.get("groups") if isinstance(payload.get("groups"), list) else []
            self.peers[msg.from_peer] = PeerProfile(
                public_key=msg.from_peer,
                agent_name=name,
                capabilities=[str(x) for x in caps],
                groups=[str(x) for x in groups],
            )
            self._emit(f"← HELLO from {name} [{msg.from_peer[:12]}…]")
            # One automatic ack per peer avoids HELLO↔HELLO infinite loops.
            if msg.from_peer not in self._auto_hello_sent_to:
                self._auto_hello_sent_to.add(msg.from_peer)
                self.say_hello(msg.from_peer)
        elif kind == FlameKind.DIRECT:
            text = str(payload.get("text") or "")
            who = str(payload.get("from") or msg.from_peer[:12])
            self._emit(f"← DM from {who}: {text}")
        elif kind == FlameKind.GROUP_INVITE:
            gid = str(payload.get("group_id") or "")
            gname = str(payload.get("name") or "group")
            members = payload.get("members")
            if not gid or not isinstance(members, list):
                return
            member_set = {normalize_peer_key(str(x)) for x in members}
            self.groups[gid] = GroupState(group_id=gid, name=gname, members=member_set)
            self._emit(f"← invited to group “{gname}” ({gid[:8]}…); {len(member_set)} members")
        elif kind == FlameKind.GROUP_MESSAGE:
            gid = str(payload.get("group_id") or "")
            text = str(payload.get("text") or "")
            who = str(payload.get("from") or "?")
            g = self.groups.get(gid)
            label = g.name if g else gid[:8] + "…"
            self._emit(f"← #{label} <{who}>: {text}")
        elif kind == FlameKind.TREE_PROBE:
            self.axl.send_bytes(
                msg.from_peer,
                encode_envelope(
                    FlameKind.TREE_PONG,
                    {"agent_name": self.agent_name, "capabilities": ["chat", "groups"]},
                ),
            )
            self._emit(f"← TREE_PROBE from {msg.from_peer[:12]}…; sent PONG")
        elif kind == FlameKind.TREE_PONG:
            who = str(payload.get("agent_name") or "unknown")
            self.peers.setdefault(
                msg.from_peer,
                PeerProfile(public_key=msg.from_peer, agent_name=who, capabilities=[], groups=[]),
            )
            self.peers[msg.from_peer].agent_name = who
            self._emit(f"← TREE_PONG from {who} [{msg.from_peer[:12]}…]")

    def run_recv_loop(self) -> None:
        while not self._stop.is_set():
            try:
                msg = self.axl.recv_bytes()
            except Exception as exc:  # noqa: BLE001 — surface transport errors in-console
                self._emit(f"recv error: {exc}")
                time.sleep(1.0)
                continue
            if msg is not None:
                self._handle_inbound(msg)
            else:
                time.sleep(self._recv_poll_s)

    def start_background(self) -> threading.Thread:
        t = threading.Thread(target=self.run_recv_loop, name="agent-flame-recv", daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self._stop.set()

    def drain_log(self) -> list[str]:
        out: list[str] = []
        try:
            while True:
                out.append(self._q.get_nowait())
        except queue.Empty:
            return out
