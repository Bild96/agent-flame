"""JSON payloads carried inside AXL /send bodies (plain JSON, not MCP/A2A envelopes)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping
from uuid import uuid4

PROTOCOL_VERSION = 1
ENVELOPE_MAGIC = "agent_flame"
PEER_KEY_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class FlameKind(str, Enum):
    HELLO = "flame.hello"
    DIRECT = "flame.direct"
    GROUP_INVITE = "flame.group.invite"
    GROUP_MESSAGE = "flame.group.message"
    TREE_PROBE = "flame.tree.probe"
    TREE_PONG = "flame.tree.pong"


def normalize_peer_key(key: str) -> str:
    k = key.strip().lower()
    if not PEER_KEY_PATTERN.fullmatch(k):
        raise ValueError("peer id must be a 64-character hex ed25519 public key")
    return k


def new_group_id() -> str:
    return str(uuid4())


def encode_envelope(kind: FlameKind, payload: Mapping[str, Any]) -> bytes:
    body = {
        "v": PROTOCOL_VERSION,
        "app": ENVELOPE_MAGIC,
        "kind": kind.value,
        "payload": dict(payload),
    }
    return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def decode_envelope(raw: bytes) -> tuple[FlameKind, dict[str, Any]] | None:
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(doc, dict):
        return None
    if doc.get("app") != ENVELOPE_MAGIC or doc.get("v") != PROTOCOL_VERSION:
        return None
    kind_raw = doc.get("kind")
    payload = doc.get("payload")
    if not isinstance(kind_raw, str) or not isinstance(payload, dict):
        return None
    try:
        kind = FlameKind(kind_raw)
    except ValueError:
        return None
    return kind, payload


@dataclass
class PeerProfile:
    """Application-level view of another agent (distinct from AXL node key metadata)."""

    public_key: str
    agent_name: str
    capabilities: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)


@dataclass
class GroupState:
    group_id: str
    name: str
    members: set[str] = field(default_factory=set)
