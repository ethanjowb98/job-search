"""Claude Code hook used by sessions inside the job board: tells the board the session's state.

Run by Claude Code as: python features/notify.py <working|waiting|idle|notification>
Prints nothing and always exits 0, so it never changes what Claude does.
"""
import json
import os
import sys
import urllib.request


def state_for(argument, payload):
    """Notifications cover several things; only a permission request means Claude is blocked."""
    if argument != "notification":
        return argument
    text = f"{payload.get('notification_type', '')} {payload.get('message', '')}".lower()
    return "waiting" if "permission" in text else None


def main():
    try:
        try:
            payload = json.loads(sys.stdin.buffer.read() or b"{}")
        except ValueError:
            payload = {}
        url = os.environ.get("BOARD_NOTIFY_URL")
        state = state_for(sys.argv[1], payload if isinstance(payload, dict) else {})
        if url and state:
            request = urllib.request.Request(
                url, data=json.dumps({"state": state}).encode(),
                headers={"Content-Type": "application/json", "X-Board": "1",
                         "X-Hook-Key": os.environ.get("BOARD_NOTIFY_KEY", "")})
            urllib.request.urlopen(request, timeout=3).close()
    except Exception:  # the board may be gone; a hook must not disturb the session
        pass


if __name__ == "__main__":
    main()
