"""Tests for zymphony.notifications: Discord webhook and no-op notifier."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from zymphony.notifications import DiscordNotifier, Notifier, make_notifier

WEBHOOK = "https://discord.com/api/webhooks/123/abc"


# ---------------------------------------------------------------------------
# make_notifier
# ---------------------------------------------------------------------------


class TestMakeNotifier:
    def test_returns_discord_notifier_when_url_set(self):
        config = SimpleNamespace(discord_webhook_url=WEBHOOK)
        assert isinstance(make_notifier(config), DiscordNotifier)

    def test_returns_noop_when_url_empty(self):
        config = SimpleNamespace(discord_webhook_url="")
        notifier = make_notifier(config)
        assert type(notifier) is Notifier

    def test_returns_noop_when_attribute_missing(self):
        notifier = make_notifier(SimpleNamespace())
        assert type(notifier) is Notifier


# ---------------------------------------------------------------------------
# No-op notifier
# ---------------------------------------------------------------------------


class TestNoopNotifier:
    def test_methods_do_nothing(self):
        notifier = Notifier()
        # Must not raise and must not touch the network.
        notifier.notify_success(playlist_id="id", playlist_name="Name", track_count=3)
        notifier.notify_failure(playlist_id="id", error=RuntimeError("boom"))


# ---------------------------------------------------------------------------
# Discord notifier
# ---------------------------------------------------------------------------


class TestDiscordNotifier:
    @patch("zymphony.notifications.requests.post")
    def test_success_posts_embed(self, mock_post):
        mock_post.return_value = MagicMock(raise_for_status=MagicMock())
        DiscordNotifier(WEBHOOK).notify_success(
            playlist_id="pid", playlist_name="Los 90", track_count=42
        )
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        assert args[0] == WEBHOOK
        embed = kwargs["json"]["embeds"][0]
        assert "✅" in embed["title"]
        values = {f["name"]: f["value"] for f in embed["fields"]}
        assert values["Playlist"] == "Los 90"
        assert values["Tracks"] == "42"
        assert values["ID"] == "pid"

    @patch("zymphony.notifications.requests.post")
    def test_failure_posts_embed_with_error(self, mock_post):
        mock_post.return_value = MagicMock(raise_for_status=MagicMock())
        DiscordNotifier(WEBHOOK).notify_failure(
            playlist_id="pid", error=RuntimeError("network down")
        )
        embed = mock_post.call_args.kwargs["json"]["embeds"][0]
        assert "❌" in embed["title"]
        values = {f["name"]: f["value"] for f in embed["fields"]}
        assert values["Playlist ID"] == "pid"
        assert "network down" in values["Error"]

    @patch("zymphony.notifications.requests.post")
    def test_falls_back_to_class_name_for_empty_error(self, mock_post):
        mock_post.return_value = MagicMock(raise_for_status=MagicMock())
        DiscordNotifier(WEBHOOK).notify_failure(playlist_id="pid", error=RuntimeError())
        values = {
            f["name"]: f["value"]
            for f in mock_post.call_args.kwargs["json"]["embeds"][0]["fields"]
        }
        assert values["Error"] == "RuntimeError"

    @patch("zymphony.notifications.requests.post")
    def test_truncates_very_long_error(self, mock_post):
        mock_post.return_value = MagicMock(raise_for_status=MagicMock())
        DiscordNotifier(WEBHOOK).notify_failure(
            playlist_id="pid", error=RuntimeError("x" * 5000)
        )
        error_value = {
            f["name"]: f["value"]
            for f in mock_post.call_args.kwargs["json"]["embeds"][0]["fields"]
        }["Error"]
        assert len(error_value) <= 1600
        assert error_value.endswith("…")

    @patch("zymphony.notifications.requests.post")
    def test_network_error_is_swallowed(self, mock_post):
        mock_post.side_effect = RuntimeError("connection refused")
        # Must not propagate — notifications are best-effort.
        DiscordNotifier(WEBHOOK).notify_success(
            playlist_id="pid", playlist_name="Name", track_count=1
        )

    @patch("zymphony.notifications.requests.post")
    def test_http_error_status_is_swallowed(self, mock_post):
        resp = MagicMock()
        resp.raise_for_status.side_effect = RuntimeError("404")
        mock_post.return_value = resp
        DiscordNotifier(WEBHOOK).notify_failure(
            playlist_id="pid", error=RuntimeError("boom")
        )
