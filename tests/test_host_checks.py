"""scripts/host_checks.py: tokens warn 14 and 3 days out, a lab that stops writing is reported, an unreadable check says
nothing, the token is never printed; and tick.sh's streak helper alerts once per failure and once on recovery."""
import os, re, subprocess, sys, tempfile, unittest, urllib.error
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import host_checks as H

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=timezone.utc).timestamp()
SECRET = "github_pat_NOT_A_REAL_TOKEN_0123456789"


class Resp:
    def __init__(self, head): self.headers = {H.HEADER: head} if head else {}
    def __enter__(self): return self
    def __exit__(self, *a): return False


def run(head=None, factory=None, err=None, env=None):
    def opener(req, timeout):
        if err:
            raise err
        return Resp(head)
    out = H.lines({"GH_TOKEN": SECRET} if env is None else env, factory or {}, NOW, opener)
    return {l.split(" ", 2)[0]: l.split(" ", 2)[1:] for l in out}


class HostChecks(unittest.TestCase):
    def test_server_token(self):
        self.assertEqual({k: v[0] for k, v in run("2027-02-01 05:00:00 UTC").items()}, {"server-token-14d": "ok", "server-token-3d": "ok"})
        r = run("2027-01-02 05:00:00 UTC")
        self.assertEqual((r["server-token-14d"][0], r["server-token-3d"][0]), ("fail", "ok"))
        self.assertIn("2027-01-02", r["server-token-14d"][1])
        self.assertNotIn(SECRET, str(r))
        self.assertEqual(run("2026-12-24 05:00:00 UTC")["server-token-3d"][0], "fail")
        self.assertEqual(run(None)["server-token-14d"], ["ok"])                      # a token without an expiry date

    def test_unreadable_says_nothing(self):
        for err in (urllib.error.URLError("down"), TimeoutError(), urllib.error.HTTPError(H.URL, 401, "", {}, None)):
            self.assertEqual(run(err=err), {})
        self.assertEqual(run("someday"), {})
        self.assertEqual(run(env={}), {})

    def test_lab(self):
        f = lambda gen, **k: run(env={}, factory=dict({"gen": gen}, **k))
        self.assertEqual({k: v[0] for k, v in f("2026-12-20T15:00:00Z").items()}, {"lab-nightly": "ok", "lab-nightly-7d": "ok"})
        self.assertEqual({k: v[0] for k, v in f("2026-12-20T13:00:00Z").items()}, {"lab-nightly": "fail", "lab-nightly-7d": "ok"})
        self.assertEqual({k: v[0] for k, v in f("2026-11-03T12:39:43Z").items()}, {"lab-nightly": "fail", "lab-nightly-7d": "fail"})
        r = f("2026-12-22T12:00:00Z", token_expires="2026-12-30T05:00:00Z")
        self.assertEqual((r["lab-token-14d"][0], r["lab-token-3d"][0]), ("fail", "ok"))

    @unittest.skipIf(os.name == "nt", "bash")
    def test_tick_alerts_once_and_on_recovery(self):
        tick = (ROOT / "ops/alwaysdata/tick.sh").read_text()
        helper = re.search(r"^streak\(\) \{.*?^\}", tick, re.S | re.M).group(0)
        loop = re.search(r"^    while read -r name result message; do.*?^    done", tick, re.S | re.M).group(0)
        with tempfile.TemporaryDirectory() as d:
            def tickle(lines):
                script = f'set -uo pipefail\nBASE="{d}"\nalert() {{ echo "ALERT $2 $1"; }}\n{helper}\n{loop} <<\'X\'\n{lines}\nX\n'
                r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
                self.assertEqual((r.returncode, r.stderr), (0, ""))
                return r.stdout.splitlines()
            bad = "lab-nightly fail The lab's nightly has \"stopped\" $HOME for 2 days."
            self.assertEqual(tickle("lab-nightly ok"), [])
            self.assertEqual(tickle(bad), ["ALERT 4 The lab's nightly has \"stopped\" $HOME for 2 days."])
            self.assertEqual(tickle(bad), [])
            self.assertEqual(tickle(""), [])                                         # unreadable: neither alerts nor clears
            self.assertEqual(len(tickle("lab-nightly ok")), 1)
            self.assertEqual(tickle("lab-nightly ok"), [])


if __name__ == "__main__":
    unittest.main()
