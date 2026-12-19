"""Behavior contract for the bundled archive-first social routing pointer."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil

from hermes_cli.plugins import get_plugin_manager


_PLUGIN = Path(__file__).parents[2] / "plugins" / "social-source-routing" / "__init__.py"
_SPEC = importlib.util.spec_from_file_location("social_source_routing_test_plugin", _PLUGIN)
assert _SPEC is not None and _SPEC.loader is not None
routing = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(routing)


def _context(message: object, history: list[dict] | None = None):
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
    assert "skills_list" in context
    assert "social-media-source-archiving" not in context
    assert "archive original media/text" in context
    assert "do not preload a skill" in context
    assert "Never guess, duplicate, or mutate a destination." in context


def test_pointer_exactly_distinguishes_archive_capability_and_destination_fallbacks():
    context = _context("https://x.com/example/status/123")

    assert context == (
        f"[social-source-routing {routing._POLICY_VERSION} sha256:{routing._POLICY_SHA256}] "
        "Public social source detected. Before action, use skills_list to discover enabled archive-first "
        "and social-intake capabilities; do not preload a skill or call skills_view for a named capability "
        "unless it appears in that inventory. If no archive-first capability is available, say archive-only "
        "and route the user to an enabled social-intake capability; do not ask a destination question. If an "
        "archive-first capability is available and no explicit destination is given, archive original media/text, "
        "transcribe/extract, hash/version the source, then classify and ask one destination question. If an "
        "explicit destination is given, honor it only after live verification. Never guess, duplicate, or mutate "
        "a destination."
    )


def test_explicit_destination_keeps_destination_verification_contract():
    message = "Archive https://x.com/example/status/123 and add it to Finance OS."
    context = _context(message, [{"role": "user", "content": message}])

    assert context is not None
    assert "If an explicit destination is given, honor it only after live verification." in context


def test_multiple_urls_inject_one_pointer_for_the_request():
    message = "https://www.youtube.com/watch?v=alpha and https://www.threads.net/@author/post/CODE"
    context = _context(message, [{"role": "user", "content": message}])

    assert context is not None
    assert context.count("[social-source-routing") == 1
    assert routing.supported_social_urls(
        message
    ) == (
        "https://www.youtube.com/watch?v=alpha",
        "https://www.threads.net/@author/post/CODE",
    )


def test_multiple_social_urls_scan_history_once_per_hook_invocation(monkeypatch):
    urls = tuple(f"https://x.com/example/status/{index}" for index in range(8))
    message = " ".join(urls)
    history = [{"role": "user", "content": urls[0]}]
    original = routing._prior_user_urls
    calls = 0

    def spy(conversation_history, current_user_message=None):
        nonlocal calls
        calls += 1
        return original(conversation_history, current_user_message)

    monkeypatch.setattr(routing, "_prior_user_urls", spy)

    assert _context(message, history) is not None
    assert calls == 1
    assert history == [{"role": "user", "content": urls[0]}]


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


def test_current_user_row_is_not_treated_as_a_prior_turn():
    url = "https://www.instagram.com/p/ABC123/"

    assert _context(url, [{"role": "user", "content": url}]) is not None


def test_multimodal_text_part_routes_on_the_first_turn():
    message = [
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc"}},
        {"type": "text", "text": "Archive https://www.instagram.com/p/ABC123/"},
    ]

    assert _context(message, [{"role": "user", "content": message}]) is not None
    assert routing.supported_social_urls(message) == ("https://www.instagram.com/p/ABC123/",)


def test_unsupported_or_nested_content_does_not_supply_urls():
    content = [
        {"type": "image_url", "text": "https://x.com/example/status/1"},
        {"text": "https://x.com/example/status/2"},
        {"type": "text", "text": ["https://x.com/example/status/3"]},
        {"type": "text", "text": {"nested": "https://x.com/example/status/4"}},
        [{"type": "text", "text": "https://x.com/example/status/5"}],
    ]

    assert routing.supported_social_urls(content) == ()
    assert _context(content) is None


def test_second_identical_url_turn_is_suppressed_after_current_row_is_excluded():
    url = "https://www.instagram.com/p/ABC123/"
    history = [
        {"role": "user", "content": url},
        {"role": "assistant", "content": "Captured."},
        {"role": "user", "content": url},
    ]

    assert _context(url, history) is None


def test_real_discovery_hook_routes_first_turn_with_clean_skill_inventory(tmp_path, monkeypatch):
    """The production hook receives history after the current user row is appended."""
    home = tmp_path / "clean-profile"
    plugin = home / "plugins" / "social-source-routing"
    shutil.copytree(_PLUGIN.parent, plugin)
    (home / "config.yaml").write_text("plugins:\n  enabled: [social-source-routing]\n")
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_BUNDLED_PLUGINS", str(home / "no-bundled-plugins"))
    monkeypatch.delenv("HERMES_ENABLE_PROJECT_PLUGINS", raising=False)
    monkeypatch.chdir(home)

    url = "https://www.youtube.com/watch?v=first-turn"
    manager = get_plugin_manager()
    try:
        manager.discover_and_load()
        assert not list((home / "skills").rglob("SKILL.md"))
        results = manager.invoke_hook(
            "pre_llm_call", user_message=url,
            conversation_history=[{"role": "user", "content": url}],
        )
        assert len(results) == 1
        assert "skills_list" in results[0]["context"]
        assert "social-media-source-archiving" not in results[0]["context"]
    finally:
        manager.unload()


def test_x_threads_pinterest_and_youtube_public_url_families_are_supported():
    urls = (
        "https://x.com/example/status/1",
        "https://www.threads.com/@example/post/ABC",
        "https://pin.it/abcDEF",
        "https://youtu.be/abcDEF",
    )

    assert routing.supported_social_urls(" ".join(urls)) == urls


def test_multimodal_duplicate_is_suppressed_but_new_url_is_routed():
    first = [{"type": "text", "text": "https://www.instagram.com/p/ABC123/"}]
    second = [
        {"type": "text", "text": "https://www.instagram.com/p/ABC123/"},
        {"type": "text", "text": "https://x.com/example/status/2"},
    ]
    history = [
        {"role": "user", "content": first},
        {"role": "assistant", "content": "Captured."},
        {"role": "user", "content": second},
    ]

    assert _context(second, history) is not None
    assert _context(first, history) is None


def test_invalid_port_url_is_ignored_without_raising():
    assert routing.supported_social_urls("https://example.com:abc/path") == ()
    assert _context("https://example.com:abc/path") is None


def test_invalid_port_does_not_hide_later_supported_url():
    message = "https://example.com:abc/path https://x.com/example/status/123"

    assert routing.supported_social_urls(message) == ("https://x.com/example/status/123",)
    assert _context(message) is not None
