"""Real client IP for rate limiting behind proxies, without trusting spoofable headers (D-031)."""

import ipaddress
from functools import lru_cache

from fastapi import Request

from cookcircle_api.settings import get_settings


@lru_cache(maxsize=8)
def _networks(cidrs: tuple[str, ...]) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    return tuple(ipaddress.ip_network(c, strict=False) for c in cidrs)


def _trusted(ip: str) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in net for net in _networks(tuple(get_settings().trusted_proxy_cidrs)))


def client_ip(request: Request) -> str:
    """Peer address, or the forwarded client when the peer is a configured trusted proxy.

    `CF-Connecting-IP` (Cloudflare) wins; otherwise walk `X-Forwarded-For` from the right,
    skipping trusted proxies, and take the first untrusted hop.
    """
    peer = request.client.host if request.client else "unknown"
    if not _trusted(peer):
        return peer
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        return cf.strip()
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(hops):
        if not _trusted(hop):
            return hop
    return peer
