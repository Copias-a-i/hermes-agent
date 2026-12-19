"""Behavior contract for the bundled archive-first social routing pointer."""

from __future__ import annotations

import importlib.util
from pathlib import Path


_PLUGIN = Path(__file__).parents[2] / "plugins" / "social-source-routing" / "__init__.py"
_SPEC = importlib.util.spec_from_file_location("social_source_routing_test_plugin", _PLUGIN)
assert _SPEC is not None and _SPEC.loader is not None
routing = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(routing)


def _context(message: str, history: list[dict] | None = None):
    result = routing._on_pre_llm_call(user_message=message, conversation_history=history or [])
    return None if result is None else result["context"]


def test_registers_only_the_request_time_pre_llm_hook():
    registered: list[tuple[str, object]] = []

    class Context:
        def register_hook(self, name, callback):
            registered.append((name, callback))

    routing.register(Context())

    assert registered == [("pre_llm_call", routing._on_pre_llm_call)]


def test_direct_bare_post_url_injects_versioned_archive_first_pointer():
    context = _context("https://www.instagram.com/p/ABC123/")

    assert context is not None
    assert "social-source-routing/v1" in context
    assert "sha256:" in context
    assert "social-media-source-archiving" in context
    assert "archive original media/text" in context
    assert "Never guess, duplicate, or mutate a destination." in context


def test_url_with_explicit_destination_keeps_destination_verification_contract():
    context = _context("Archive https://x.com/example/status/123 and add it to Finance OS.")

    assert context is not None
    assert "Honor only an explicit destination after live verification" in context
    assert "archive-only and ask one destination question" in context


def test_multiple_urls_inject_one_pointer_for_the_request():
    context = _context(
        "https://www.youtube.com/watch?v=alpha and https://www.threads.net/@author/post/CODE"
    )

    assert context is not None
    assert context.count("[social-source-routing") == 1
    assert routing.supported_social_urls(
        "https://www.youtube.com/watch?v=alpha and https://www.threads.net/@author/post/CODE"
    ) == (
        "https://www.youtube.com/watch?v=alpha",
        "https://www.threads.net/@author/post/CODE",
    )


def test_private_unsupported_and_ordinary_messages_do_not_intercept():
    assert _context("Please review https://instagram.com/example") is None
    assert _context("https://evil.instagram.com/p/ABC") is None
    assert _context("http://www.instagram.com/p/ABC") is None
    assert _context("https://www.youtube.com/channel/UC123") is None
    assert _context("Can you summarize this meeting?") is None


def test_repeat_is_not_injected_on_turns_two_or_three():
    url = "https://www.pinterest.com/pin/123456/"
    history = [{"role": "user", "content": url}, {"role": "assistant", "content": "Captured."}]

    assert _context(url, history) is None
    assert _context("Please continue.", history) is None


def test_x_threads_pinterest_and_youtube_public_url_families_are_supported():
    urls = (
        "https://x.com/example/status/1",
        "https://www.threads.com/@example/post/ABC",
        "https://pin.it/abcDEF",
        "https://youtu.be/abcDEF",
    )

    assert routing.supported_social_urls(" ".join(urls)) == urls
