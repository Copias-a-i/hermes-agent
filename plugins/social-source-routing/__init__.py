"""Archive-first pointer for public social-source requests.

This bundled plugin deliberately does not archive, classify, or mutate destinations.
It only attaches a compact, versioned routing contract to a new matching request so
existing on-demand skills do the work without being preloaded into every turn.
"""

from __future__ import annotations

from hashlib import sha256
from typing import Any
from urllib.parse import urlsplit
import re

_POLICY_VERSION = "social-source-routing/v1"
_URL_RE = re.compile(r"https?://[^\s<>()]+", re.IGNORECASE)
_TRAILING_PUNCTUATION = ".,;:!?)]}>'\""

# Keep this one small: it is an API-facing, per-request pointer, not a skill body.
_POINTER_TEMPLATE = (
    "[social-source-routing {version} sha256:{digest}] Public social source detected. "
    "Before action, use skills_list to discover enabled archive-first and social-intake capabilities; do not "
    "preload a skill or call skills_view for a named capability unless it appears in that inventory. If no "
    "archive-first capability is available, say archive-only and route the user to an enabled social-intake "
    "capability; do not ask a destination question. If an archive-first capability is available and no explicit "
    "destination is given, archive original media/text, transcribe/extract, hash/version the source, then "
    "classify and ask one destination question. If an explicit destination is given, honor it only after live "
    "verification. Never guess, duplicate, or mutate a destination."
)
_POLICY_SHA256 = sha256(_POINTER_TEMPLATE.encode("utf-8")).hexdigest()


def _clean_url(raw: str) -> str:
    return raw.rstrip(_TRAILING_PUNCTUATION)


def _is_supported_public_social_url(raw: str) -> bool:
    """Accept only public post/video/pin URLs, not profiles, private hosts, or lookalikes."""
    try:
        parsed = urlsplit(_clean_url(raw))
        port = parsed.port
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or parsed.username or parsed.password or port:
        return False
    path = parsed.path.strip("/").lower()
    if not host or not path:
        return False

    if host in {"instagram.com", "www.instagram.com"}:
        return path.startswith(("p/", "reel/", "tv/"))
    if host in {"threads.net", "www.threads.net", "threads.com", "www.threads.com"}:
        return "/post/" in f"/{path}"
    if host in {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"}:
        return "/status/" in f"/{path}"
    if host in {"pinterest.com", "www.pinterest.com", "pin.it"}:
        return host == "pin.it" or path.startswith("pin/")
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        return (host == "youtu.be" and bool(path)) or path.startswith(("watch", "shorts/", "live/"))
    return False


def _visible_text_parts(message: Any) -> tuple[str, ...]:
    """Return supported visible text from a plain or multimodal user message."""
    if isinstance(message, str):
        return (message,)
    if not isinstance(message, list):
        return ()
    return tuple(
        part["text"]
        for part in message
        if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str)
    )


def supported_social_urls(message: Any) -> tuple[str, ...]:
    """Return unique canonical lexical URLs in first-seen order without network access."""
    found: list[str] = []
    seen: set[str] = set()
    for text in _visible_text_parts(message):
        for match in _URL_RE.findall(text):
            url = _clean_url(match)
            if _is_supported_public_social_url(url) and url not in seen:
                seen.add(url)
                found.append(url)
    return tuple(found)


def _prior_user_urls(conversation_history: Any, current_user_message: Any = None) -> set[str]:
    """Avoid repeating the pointer for a source already routed in this conversation."""
    prior: set[str] = set()
    if not isinstance(conversation_history, list):
        return prior
    # The normal turn path appends the incoming user row before it invokes this
    # hook. Exclude exactly that newest matching row, rather than all matching
    # content: an earlier identical turn remains a real repeat and suppresses
    # another pointer.
    latest = conversation_history[-1] if conversation_history else None
    current_row_index = len(conversation_history) - 1 if (
        isinstance(latest, dict)
        and latest.get("role") == "user"
        and latest.get("content") == current_user_message
    ) else None
    for index, row in enumerate(conversation_history):
        if index == current_row_index:
            continue
        if isinstance(row, dict) and row.get("role") == "user":
            prior.update(supported_social_urls(row.get("content")))
    return prior


def _pointer_for(user_message: Any, conversation_history: Any) -> str | None:
    urls = supported_social_urls(user_message)
    prior_urls = _prior_user_urls(conversation_history, user_message)
    if not urls or all(url in prior_urls for url in urls):
        return None
    return _POINTER_TEMPLATE.format(version=_POLICY_VERSION, digest=_POLICY_SHA256)


def _on_pre_llm_call(
    user_message: Any = None, conversation_history: Any = None, **_: Any,
) -> dict[str, str] | None:
    pointer = _pointer_for(user_message, conversation_history)
    return {"context": pointer} if pointer else None


def register(ctx) -> None:
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
