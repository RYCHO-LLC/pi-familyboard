"""Monitor backlight over DDC/CI (ddcutil).
- Power saver: brightness 0 keeps the HDMI signal on, so the monitor never shows "No signal", but the backlight goes dark.
- Night mode (step 5.2): the board asks for NIGHT when it sits untouched late at night, DAY again on a touch."""
import logging
import subprocess

log = logging.getLogger("uvicorn.error")
DAY, NIGHT = 90, 20  # brightness %, tune to taste


def set_level(level: int) -> bool:
    """Set the backlight (0 = off). False if the monitor or ddcutil isn't there."""
    try:
        subprocess.run(["ddcutil", "setvcp", "10", str(level)], capture_output=True, text=True, timeout=10, check=True)
        return True
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("backlight %s failed: %s", level, e)
        return False
