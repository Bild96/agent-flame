from agent_flame.protocol import (
    FlameKind,
    decode_envelope,
    encode_envelope,
    normalize_peer_key,
)


def test_normalize_peer_key():
    k = "a" * 64
    assert normalize_peer_key(k.upper()) == k


def test_roundtrip_envelope():
    body = encode_envelope(FlameKind.HELLO, {"agent_name": "x", "capabilities": ["c"]})
    parsed = decode_envelope(body)
    assert parsed is not None
    kind, payload = parsed
    assert kind == FlameKind.HELLO
    assert payload["agent_name"] == "x"
