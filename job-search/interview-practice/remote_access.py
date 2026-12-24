"""Phone access to the job board and the practice page over Tailscale (`tailscale serve`).

Both servers listen on 127.0.0.1 only. When job-search/db/remote.json exists, they also accept the
requests Tailscale forwards to them, if the request names this machine's Tailscale address and comes
from the Tailscale account in the file:

    {"host": "<machine>.<tailnet>.ts.net", "login": "<the account's login>"}

Whoever passes this check can run commands on this machine (the board's terminal), so the login is
checked as well as the address. `tailscale serve` removes any Tailscale-User-Login header the sender
put there before adding its own, and adds none for public (Funnel) visitors or tagged devices, who are
therefore refused. That only holds because the servers can't be reached except from this machine.
"""
import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / "db" / "remote.json"
LOCAL = ("127.0.0.1", "localhost")
LOGIN = "Tailscale-User-Login"
FORWARDED = (LOGIN, "X-Forwarded-For", "X-Forwarded-Host")  # present only on requests a proxy passed on


def config():
    """(host, login), or None when phone access isn't set up."""
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8-sig"))  # Windows editors may add a BOM
        host, login = data["host"].strip().rstrip(".").lower(), data["login"].strip().lower()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return (host, login) if host and login else None


def kind(headers):
    """Where a request comes from: "local", "remote" (the phone), or None for one to refuse."""
    host = (headers.get("Host") or "").split(":")[0].lower()
    if host in LOCAL:
        # A forwarded request that calls itself local is not local.
        return None if any(headers.get(name) is not None for name in FORWARDED) else "local"
    known = config()
    if known and host == known[0] and (headers.get(LOGIN) or "").lower() == known[1]:
        return "remote"
    return None


def origin_ok(headers, where):
    """Browsers send Origin on writes; scripts and hooks don't. It must be the server's own address,
    which the phone reaches over HTTPS."""
    origin = headers.get("Origin")
    scheme = "https" if where == "remote" else "http"
    return not origin or origin == f"{scheme}://{headers.get('Host')}"


def url(port=443):
    """The phone's address for `port`, or None when phone access isn't set up."""
    known = config()
    if not known:
        return None
    return f"https://{known[0]}/" if port == 443 else f"https://{known[0]}:{port}/"

