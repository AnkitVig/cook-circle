"""Diet-culture watch list and the NEDIC support interstitial (gap 13, T37; D-063).

The term list is maintained by trust and safety and is never committed to the repository. It is
loaded, in order of precedence, from:

1. `COOKCIRCLE_WATCHLIST_FILE`: a path to a UTF-8 file, one term per line (`#` starts a comment);
2. `COOKCIRCLE_SECRETS_DIR/watchlist_terms` (Docker/ECS secret file convention, D-091);
3. `WATCHLIST_TERMS`: comma-separated terms.

With nothing configured the list is empty: nothing matches and no interstitial is shown. Matched
terms are never logged or returned to clients; they are stored only as moderation evidence.
"""

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# Look-alike characters people use to dodge filters ("th1n", "$kinny").
_LEET = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s", "!": "i"}
)
_NON_WORD = re.compile(r"[^a-z0-9]+")
_HASHTAG = re.compile(r"#([\w.]+)", re.UNICODE)


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(_NON_WORD.sub(" ", stripped.translate(_LEET)).split())


def _compact(text: str) -> str:
    return normalize(text).replace(" ", "")


@dataclass(frozen=True)
class WatchList:
    terms: tuple[str, ...]

    def matches(self, text: str | None) -> list[str]:
        """Terms found as whole words/phrases, or as a whole hashtag (`#some_term`)."""
        if not text or not self.terms:
            return []
        padded = f" {normalize(text)} "
        tags = {_compact(t) for t in _HASHTAG.findall(text)}
        found = []
        for term in self.terms:
            if f" {term} " in padded or term.replace(" ", "") in tags:
                found.append(term)
        return found


_cache: tuple[tuple[str | None, ...], WatchList] | None = None


def _source() -> tuple[str | None, ...]:
    path = os.environ.get("COOKCIRCLE_WATCHLIST_FILE")
    secrets_dir = os.environ.get("COOKCIRCLE_SECRETS_DIR")
    secret_path = str(Path(secrets_dir) / "watchlist_terms") if secrets_dir else None
    mtimes = []
    for p in (path, secret_path):
        try:
            mtimes.append(str(os.path.getmtime(p)) if p else None)
        except OSError:
            mtimes.append(None)
    return (path, secret_path, *mtimes, os.environ.get("WATCHLIST_TERMS"))


def _read_lines(path: str) -> list[str]:
    try:
        content = Path(path).read_text(encoding="utf-8")
    except OSError:
        return []
    return [line.split("#", 1)[0] for line in content.splitlines()]


def load() -> WatchList:
    """The current list; re-read when the file or variable changes."""
    global _cache
    key = _source()
    if _cache is not None and _cache[0] == key:
        return _cache[1]
    path, secret_path = key[0], key[1]
    raw: list[str] = []
    if path:
        raw = _read_lines(path)
    elif secret_path and os.path.isfile(secret_path):
        raw = _read_lines(secret_path)
    elif key[-1]:
        raw = (key[-1] or "").split(",")
    terms = tuple(sorted({n for n in (normalize(t) for t in raw) if n}))
    _cache = (key, WatchList(terms))
    return _cache[1]


def matches(*texts: str | None) -> list[str]:
    wl = load()
    out: list[str] = []
    for t in texts:
        for term in wl.matches(t):
            if term not in out:
                out.append(term)
    return out


# Canadian support resources shown before any watch-list search result (gap 13, T37).
NEDIC_INTERSTITIAL: dict[str, object] = {
    "kind": "nedic",
    "title": "You're not alone",
    "message": (
        "If food, eating or your body feel hard right now, support is available. Talking to someone can help."
    ),
    "resources": [
        {
            "name": "National Eating Disorder Information Centre (NEDIC)",
            "phone": "1-866-633-4220",
            "url": "https://nedic.ca",
            "region": "CA",
        },
        {
            "name": "9-8-8 Suicide Crisis Helpline",
            "phone": "988",
            "url": "https://988.ca",
            "region": "CA",
        },
    ],
}
