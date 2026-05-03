"""Collect candidate peer public keys from AXL /topology (spanning tree hints)."""

from __future__ import annotations

import re
from typing import Any

from agent_flame.protocol import PEER_KEY_PATTERN

_HEX64 = re.compile(r"[0-9a-f]{64}")


def iter_json_values(obj: Any):
    if isinstance(obj, dict):
        for v in obj.values():
            yield from iter_json_values(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from iter_json_values(v)
    else:
        yield obj


def keys_from_topology(topology: dict[str, Any], *, our_key: str) -> list[str]:
    """Return unique 64-hex keys found anywhere in the topology JSON, excluding self."""
    seen: set[str] = set()
    out: list[str] = []
    for val in iter_json_values(topology):
        if isinstance(val, str) and PEER_KEY_PATTERN.fullmatch(val.strip().lower()):
            k = val.strip().lower()
            if k == our_key or k in seen:
                continue
            seen.add(k)
            out.append(k)
        elif isinstance(val, str):
            for m in _HEX64.findall(val.lower()):
                if m == our_key or m in seen:
                    continue
                seen.add(m)
                out.append(m)
    return out
