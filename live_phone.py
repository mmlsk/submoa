"""Phone alerts through ntfy, and an alarm for when SubMOA goes quiet.

A stopped program cannot say that it has stopped. So ntfy is given a
message to deliver later, and SubMOA keeps replacing it with a later one
while it runs. It reaches the phone only when SubMOA, its computer or
its connection has stopped.
https://docs.ntfy.sh/publish/#updating-scheduled-notifications

The topic works as a password, so it never appears in an error.
"""
import json
import os
import secrets
import sys
import urllib.request


def ntfy_url():
    return (os.environ.get("NTFY_URL", "").strip()
            or "https://ntfy.sh").rstrip("/")


def topic():
    return os.environ.get("NTFY_TOPIC", "").strip()


def make_topic(path):
    """Add a random topic to the settings file, readable only by you."""
    name = f"submoa-{secrets.token_hex(8)}"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600),
              "a") as handle:
        handle.write(f"NTFY_TOPIC={name}\n")
    os.environ["NTFY_TOPIC"] = name
    return name


def _ask(path="", body=None, method=None):
    headers = {"Content-Type": "application/json"}
    if os.environ.get("NTFY_TOKEN", "").strip():
        headers["Authorization"] = \
            f"Bearer {os.environ['NTFY_TOKEN'].strip()}"
    request = urllib.request.Request(
        ntfy_url() + path, body and json.dumps(body).encode(), headers,
        method=method)
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.read().decode()


def _try(*args, **kwargs):
    """False instead of an error: an alert must never stop the space."""
    if not topic():
        return False
    try:
        _ask(*args, **kwargs)
        return True
    except (OSError, ValueError) as exc:
        print(f"ntfy: {type(exc).__name__}", file=sys.stderr)
        return False


def notify(title, text, priority=3):
    """Send now, when a topic is configured."""
    return _try(body={"topic": topic(), "title": title, "message": text,
                      "priority": priority})


def set_alarm(name, due, title, text):
    """Have ntfy deliver this at `due`. Replaces an earlier `name`."""
    return _try(body={"topic": topic(), "title": title, "message": text,
                      "priority": 5, "sequence_id": name,
                      "delay": str(int(due.timestamp()))})


def clear_alarm(name):
    return _try(f"/{topic()}/{name}", method="DELETE")

