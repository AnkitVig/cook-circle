"""Forwarding headers are honoured only from trusted proxies."""

from starlette.requests import Request

from cookcircle_api.common.client_ip import _networks, client_ip
from cookcircle_api.settings import get_settings


def req(peer: str, headers: dict[str, str]) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "client": (peer, 1234), "headers": raw})


def test_untrusted_peer_cannot_spoof_forwarded_headers(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "trusted_proxy_cidrs", ["10.0.0.0/8"])
    _networks.cache_clear()
    assert client_ip(req("203.0.113.9", {"X-Forwarded-For": "1.2.3.4"})) == "203.0.113.9"
    assert client_ip(req("10.1.2.3", {"X-Forwarded-For": "198.51.100.7, 10.9.9.9"})) == "198.51.100.7"
    assert (
        client_ip(req("10.1.2.3", {"CF-Connecting-IP": "192.0.2.44", "X-Forwarded-For": "1.1.1.1"}))
        == "192.0.2.44"
    )
    assert client_ip(req("10.1.2.3", {})) == "10.1.2.3"
