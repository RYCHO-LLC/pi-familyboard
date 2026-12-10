"""Wyze cameras for Screen 3 (step 6.6), through docker-wyze-bridge (deploy/wyze/compose.yml) on this Pi.

The bridge's go2rtc answers WebRTC offers at 127.0.0.1:1984. The screen sends its offer here and this passes
it on (same origin for the page, and only for cameras listed in WYZE_CAMERAS: a trust boundary).
"""
import os
import re
import urllib.parse
import urllib.request

GO2RTC = "http://127.0.0.1:1984/api/webrtc"
MAX_CAMERAS = 4


def cameras() -> list[dict]:
    """[{"name": "Front Door", "id": "front_door"}] from WYZE_CAMERAS, in screen order. The id is the bridge's
    stream name: lowercase, spaces to underscores."""
    out = []
    for name in os.environ.get("WYZE_CAMERAS", "").split(","):
        name = name.strip()
        if name:
            out.append({"name": name, "id": re.sub(r"\s+", "_", name.lower())})
    return out[:MAX_CAMERAS]


def answer(cam: str, offer: str) -> str | None:
    """go2rtc's SDP answer to the screen's offer, or None for a camera that isn't ours.
    Raises OSError if the bridge isn't running or can't reach the camera."""
    if cam not in {c["id"] for c in cameras()}:
        return None
    req = urllib.request.Request(f"{GO2RTC}?src={urllib.parse.quote(cam)}", data=offer.encode(), method="POST",
                                 headers={"Content-Type": "application/sdp"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read().decode()
