#!/usr/bin/env python3
"""host_checks.py — what the server's hourly cycle (ops/alwaysdata/tick.sh) checks besides the bots. Prints one line per
check, "<name> ok" or "<name> fail <message>"; tick.sh turns each into one alert when it starts failing and one quiet
note when it recovers. A check that cannot be read prints nothing, so it neither alerts nor clears an alert.

  server-token-14d, -3d   this server's GH_TOKEN runs out within that many days (2026-10-31: it expired unannounced and
                          the dashboard stood still for three days). The date is the header GitHub sends with every
                          call the token makes; the token itself is never printed. An already refused token is
                          state-push's alert
  lab-token-14d, -3d      the same for the lab's token, from the date the lab writes into factory/factory.json
  lab-nightly, -7d        the AiFi Lab's nightly has not written factory/factory.json for LAB_STALE_H hours, and again
                          after a week (2026-11-04 to 12-22: it failed every night and nobody was told)"""
import json, os, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://api.github.com/repos/SproutHouse/aifi-executor"
HEADER = "github-authentication-token-expiration"
LAB_STALE_H = 54                     # nights land 22 to 27 hours apart; the file is not rewritten when nothing changed
PAGE = "github.com/settings/personal-access-tokens"


def when(value):
    """GitHub's header date ('2027-02-01 05:00:00 UTC', or a numeric offset) or an ISO date, as a timestamp, else None."""
    v = str(value or "").strip().replace(" UTC", " +0000")
    if v.endswith("Z"):
        v = v[:-1] + "+0000"
    for f in ("%Y-%m-%d %H:%M:%S %z", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            return datetime.strptime(v, f).timestamp()
        except ValueError:
            pass
    return None


def server_expiry(token, opener=urllib.request.urlopen):
    """(readable, timestamp or None when the token has no expiry date)."""
    if not token:
        return False, None
    req = urllib.request.Request(URL, headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                                               "User-Agent": "aifi-executor/1.0"})
    try:
        with opener(req, timeout=20) as r:
            head = r.headers.get(HEADER)
    except (urllib.error.URLError, OSError):       # HTTPError included: refused, rate limited or GitHub down
        return False, None
    t = when(head)
    return (t is not None or not head), t


def token_lines(name, expires, now, fix):
    out = []
    for d in (14, 3):
        if expires is not None and expires - now < d * 86400:
            day = datetime.fromtimestamp(expires, timezone.utc).strftime("%Y-%m-%d")
            out.append(f"{name}-{d}d fail {fix[0]} expires {day}. Regenerate {fix[1]} at {PAGE} and {fix[2]}.")
        else:
            out.append(f"{name}-{d}d ok")
    return out


def lines(env, factory, now, opener=urllib.request.urlopen):
    out = []
    ok, t = server_expiry(env.get("GH_TOKEN"), opener)
    if ok:
        out += token_lines("server-token", t, now, ("The bots' server token", "aifi-server", "put it in ~/.aifi-host/env on the server"))
    if "token_expires" in factory:
        out += token_lines("lab-token", when(factory["token_expires"]), now,
                           ("The lab's GitHub token", "AiFi-lab-arena", "update the lab secret EXECUTOR_TOKEN"))
    gen = when(factory.get("gen"))
    if gen is not None:
        h = (now - gen) / 3600
        for name, limit in (("lab-nightly", LAB_STALE_H), ("lab-nightly-7d", 7 * 24)):
            out.append(f"{name} fail The lab has not finished a night for {h / 24:.0f} days, so no strategy research is "
                       "running. Open github.com/SproutHouse/aifi-lab/actions and read the last nightly run."
                       if h > limit else f"{name} ok")
    return out


def main():
    try:
        factory = json.loads((ROOT / "factory" / "factory.json").read_text())
    except (OSError, ValueError):
        factory = {}
    print("\n".join(lines(os.environ, factory, time.time())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
