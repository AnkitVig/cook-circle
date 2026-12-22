"""CSAM hash matching and content classification behind interfaces (gap 12 steps 3-4, D-091, D-132).

No provider contract is invented here. The PhotoDNA, Safer and Cloudflare adapters are explicit
stubs that refuse to run, so a misconfigured provider fails closed: the job errors, retries and
dead-letters, and the asset stays `pending` (never public). With no provider configured,
`NotConfiguredScanner` reports `configured=False` and the pipeline never publishes anything.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from cookcircle_api.settings import get_settings


@dataclass(frozen=True)
class ScanResult:
    configured: bool
    matched: bool
    provider: str
    reference: str | None = None  # provider's match/hash reference, kept for the report


class CsamScanner(Protocol):
    name: str

    async def scan(self, data: bytes, content_type: str) -> ScanResult: ...


class NotConfiguredScanner:
    """No provider: nothing matches, and nothing may become public (D-091)."""

    name = "none"

    async def scan(self, data: bytes, content_type: str) -> ScanResult:
        return ScanResult(configured=False, matched=False, provider=self.name)


class _UnimplementedScanner:
    name = "unimplemented"
    docs = ""

    async def scan(self, data: bytes, content_type: str) -> ScanResult:
        raise NotImplementedError(
            f"CSAM provider '{self.name}' has no adapter yet. Implement it against the provider's "
            f"documented API ({self.docs}) under a signed agreement before enabling it."
        )


class PhotoDnaScanner(_UnimplementedScanner):
    name = "photodna"
    docs = "Microsoft PhotoDNA Cloud Service, access granted on application"


class SaferScanner(_UnimplementedScanner):
    name = "safer"
    docs = "Thorn Safer, API documented to customers"


class CloudflareScanner(_UnimplementedScanner):
    """Cloudflare's CSAM Scanning Tool works on images served through its CDN, not as an
    upload-time API; an adapter needs a documented pre-publication check before it can gate here."""

    name = "cloudflare"
    docs = "Cloudflare CSAM Scanning Tool, zone-level configuration"


def get_scanner() -> CsamScanner:
    settings = get_settings()
    if settings.csam_provider == "none" or settings.csam_api_key is None:
        return NotConfiguredScanner()
    adapters: dict[str, type[_UnimplementedScanner]] = {
        "photodna": PhotoDnaScanner,
        "safer": SaferScanner,
        "cloudflare": CloudflareScanner,
    }
    return adapters[settings.csam_provider]()


Verdict = Literal["pass", "review", "block"]


@dataclass(frozen=True)
class ClassifierResult:
    verdict: Verdict
    provider: str
    labels: tuple[str, ...] = ()


class ContentClassifier(Protocol):
    name: str

    async def classify(self, data: bytes) -> ClassifierResult: ...


class NoopClassifier:
    """No nudity/violence classifier configured: pass. Publication still needs a CSAM scanner."""

    name = "none"

    async def classify(self, data: bytes) -> ClassifierResult:
        return ClassifierResult(verdict="pass", provider=self.name)


def get_classifier() -> ContentClassifier:
    return NoopClassifier()
