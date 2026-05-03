"""Thin HTTP client for the local AXL node bridge (localhost by default)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from agent_flame.protocol import normalize_peer_key


@dataclass
class ReceivedMessage:
    from_peer: str
    body: bytes


class AxlClient:
    """
    Talk only to your local AXL process. The node performs mesh routing, TLS, and E2EE.
    See: https://docs.gensyn.ai/tech/agent-exchange-layer
    """

    def __init__(self, base_url: str, *, timeout: float = 30.0) -> None:
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AxlClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def topology(self) -> dict[str, Any]:
        r = self._client.get(f"{self._base}/topology")
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, dict):
            raise TypeError("topology response must be a JSON object")
        return data

    def send_bytes(self, destination_peer_hex: str, body: bytes) -> None:
        dest = normalize_peer_key(destination_peer_hex)
        r = self._client.post(
            f"{self._base}/send",
            headers={"X-Destination-Peer-Id": dest},
            content=body,
        )
        r.raise_for_status()

    def recv_bytes(self) -> ReceivedMessage | None:
        r = self._client.get(f"{self._base}/recv")
        if r.status_code == 204:
            return None
        r.raise_for_status()
        sender = r.headers.get("X-From-Peer-Id")
        if not sender:
            raise RuntimeError("AXL recv missing X-From-Peer-Id header")
        return ReceivedMessage(from_peer=normalize_peer_key(sender), body=r.content)
