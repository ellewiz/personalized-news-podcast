"""Non-fatal problems worth knowing about: logged to a file in state/ (which
publish.sh commits with each episode) and, if NTFY_TOPIC is set in .env,
pushed to the phone via ntfy.sh — the same channel publish.sh uses for a
failed publish."""
import os
from datetime import datetime

import requests

from . import config

WEATHER_LOG_PATH = config.REPO_ROOT / "state" / "weather-issues.log"


def record_weather_issue(now_local: datetime, title: str, detail: str, priority: str) -> None:
    line = f"{now_local.strftime('%Y-%m-%d %H:%M %Z')}  {title}: {detail}\n"
    WEATHER_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(WEATHER_LOG_PATH, "a") as f:
        f.write(line)
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return
    try:
        requests.post(
            f"https://ntfy.sh/{topic}",
            data=detail.encode(),
            headers={"Title": f"Podcast: {title}", "Priority": priority, "Tags": "cloud"},
            timeout=10,
        )
    except Exception as exc:
        # An alert failing must never take the episode down with it.
        print(f"  could not send weather alert ({exc})", flush=True)
