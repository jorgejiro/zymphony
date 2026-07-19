"""Optional Discord webhook notifications for processing success and failure.

Notifications are best-effort: a failing or misconfigured webhook must never
interrupt the processing pipeline, so every method swallows its own errors and
only logs them.
"""

import logging

import requests

log = logging.getLogger(__name__)

_TIMEOUT_S = 10
_COLOR_SUCCESS = 0x2ECC71  # green
_COLOR_FAILURE = 0xE74C3C  # red
_MAX_ERROR_LEN = 1500  # keep well under Discord's 4096-char embed limit


class Notifier:
    """No-op notifier used when notifications are disabled."""

    def notify_success(self, *, playlist_id: str, playlist_name: str, track_count: int) -> None:
        pass

    def notify_failure(self, *, playlist_id: str, error: BaseException) -> None:
        pass


class DiscordNotifier(Notifier):
    """Sends embeds to a Discord channel via an incoming webhook URL."""

    def __init__(self, webhook_url: str):
        self._url = webhook_url

    def notify_success(self, *, playlist_id: str, playlist_name: str, track_count: int) -> None:
        self._send(
            title="✅ Compilation added",
            color=_COLOR_SUCCESS,
            fields=[
                {"name": "Playlist", "value": playlist_name or playlist_id, "inline": False},
                {"name": "Tracks", "value": str(track_count), "inline": True},
                {"name": "ID", "value": playlist_id, "inline": True},
            ],
        )

    def notify_failure(self, *, playlist_id: str, error: BaseException) -> None:
        message = str(error) or error.__class__.__name__
        if len(message) > _MAX_ERROR_LEN:
            message = message[:_MAX_ERROR_LEN] + "…"
        self._send(
            title="❌ Processing failed",
            color=_COLOR_FAILURE,
            fields=[
                {"name": "Playlist ID", "value": playlist_id, "inline": False},
                {"name": "Error", "value": message, "inline": False},
            ],
        )

    def _send(self, *, title: str, color: int, fields: list[dict]) -> None:
        payload = {"embeds": [{"title": title, "color": color, "fields": fields}]}
        try:
            resp = requests.post(self._url, json=payload, timeout=_TIMEOUT_S)
            resp.raise_for_status()
        except Exception as exc:  # noqa: BLE001 — notifications must never raise
            log.warning("Failed to send Discord notification: %s", exc)


def make_notifier(config) -> Notifier:
    """Return a :class:`DiscordNotifier` if a webhook is configured, else a no-op."""
    url = getattr(config, "discord_webhook_url", "")
    if url:
        log.info("Discord notifications enabled.")
        return DiscordNotifier(url)
    return Notifier()
