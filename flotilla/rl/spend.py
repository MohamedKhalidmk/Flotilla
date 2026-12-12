"""What the live run has cost, one number for everyone (2026-12-12): instance running hours x the hourly price, plus
the disk for every day since the instance was created (the disk bills while the instance is stopped too). The
learner's budget and the instance's auto-shutdown both read this ledger, so they agree.

The instance ticks the ledger every minute from boot (a systemd timer: `python -m flotilla.rl.spend tick`). A tick
adds the time since the previous tick when that gap is short (the instance was running throughout); after a longer
gap (the instance was stopped) it adds only one tick interval. The learner ticks it too.

    python -m flotilla.rl.spend tick  --ledger /data/rl/spend.json
    python -m flotilla.rl.spend show  --ledger /data/rl/spend.json
    python -m flotilla.rl.spend check --ledger /data/rl/spend.json --limit 167.45   # exit 3 at or over the limit
    python -m flotilla.rl.spend seed  --ledger /data/rl/spend.json --prior-usd 7.40  # spend carried from an earlier instance

prior_usd (2026-12-12): what earlier instances of the same run already spent (the L4 before the L40S), set once with
seed on the new instance and added to spent_usd, so the one budget covers the whole run.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

USD_PER_HOUR = 1.861          # g6e.xlarge on-demand, us-east-1 (2026-12-12)
DISK_GB = 150
DISK_USD_PER_GB_MONTH = 0.08  # gp3
TICK_S = 60
GAP_MAX_S = 300               # a longer gap between ticks means the instance was stopped


class Ledger:
    def __init__(self, path, usd_per_hour: float = USD_PER_HOUR, disk_gb: float = DISK_GB,
                 disk_usd_per_gb_month: float = DISK_USD_PER_GB_MONTH, created: float | None = None):
        self.path = Path(path)
        self.usd_per_hour = usd_per_hour
        self.disk_usd_per_day = disk_gb * disk_usd_per_gb_month * 12 / 365
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
        else:
            now = time.time()
            self.state = {"created": now if created is None else created, "running_seconds": 0.0, "last_tick": None, "ticks": 0}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        os.replace(tmp, self.path)

    def tick(self, now: float | None = None) -> dict:
        """Counts running time up to now and saves. Re-reads the file first, so ticks from the timer and the
        learner don't overwrite each other's counts."""
        now = time.time() if now is None else now
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
        last = self.state["last_tick"]
        if last is None:
            add = 0.0
        else:
            gap = now - last
            add = gap if 0 <= gap <= GAP_MAX_S else (TICK_S if gap > GAP_MAX_S else 0.0)
        self.state["running_seconds"] += add
        self.state["last_tick"] = now
        self.state["ticks"] += 1
        self._save()
        return self.summary(now)

    def running_hours(self) -> float:
        return self.state["running_seconds"] / 3600

    def disk_days(self, now: float | None = None) -> float:
        return max(0.0, ((time.time() if now is None else now) - self.state["created"]) / 86400)

    def spent_usd(self, now: float | None = None) -> float:
        return (self.running_hours() * self.usd_per_hour + self.disk_days(now) * self.disk_usd_per_day
                + float(self.state.get("prior_usd", 0.0)))

    def seed(self, prior_usd: float) -> dict:
        """Sets the spend carried from earlier instances (replaces any earlier seed) and saves."""
        if self.path.exists():
            self.state = json.loads(self.path.read_text())
        self.state["prior_usd"] = float(prior_usd)
        self._save()
        return self.summary()

    def stale(self, now: float | None = None, max_age_s: float = 10 * 60) -> bool:
        """True when nothing has ticked for max_age_s while someone is reading it: the timer is not running."""
        last = self.state["last_tick"]
        return last is None or (time.time() if now is None else now) - last > max_age_s

    def summary(self, now: float | None = None) -> dict:
        return {"spent_usd": round(self.spent_usd(now), 4), "running_hours": round(self.running_hours(), 4),
                "instance_usd": round(self.running_hours() * self.usd_per_hour, 4),
                "disk_days": round(self.disk_days(now), 3), "disk_usd": round(self.disk_days(now) * self.disk_usd_per_day, 4),
                "usd_per_hour": self.usd_per_hour, "disk_usd_per_day": round(self.disk_usd_per_day, 4),
                "prior_usd": round(float(self.state.get("prior_usd", 0.0)), 4)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["tick", "show", "check", "seed"])
    ap.add_argument("--ledger", default="/data/rl/spend.json")
    ap.add_argument("--usd-per-hour", type=float, default=USD_PER_HOUR)
    ap.add_argument("--disk-gb", type=float, default=DISK_GB)
    ap.add_argument("--limit", type=float, help="check: exit 3 when the spend is at or over this")
    ap.add_argument("--prior-usd", type=float, help="seed: spend carried from earlier instances of the run")
    a = ap.parse_args()
    led = Ledger(a.ledger, a.usd_per_hour, a.disk_gb)
    if a.cmd == "seed":
        if a.prior_usd is None:
            sys.exit("seed needs --prior-usd")
        s = led.seed(a.prior_usd)
    else:
        s = led.tick() if a.cmd in ("tick", "check") else led.summary()
    print(json.dumps(s))
    if a.cmd == "check":
        if a.limit is None:
            sys.exit("check needs --limit")
        sys.exit(3 if s["spent_usd"] >= a.limit else 0)


if __name__ == "__main__":
    main()
