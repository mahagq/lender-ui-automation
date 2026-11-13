#!/usr/bin/env python3
"""
Pick the next unused PAN for a lender and print the applicant details as JSON.

  python scripts/pick_pan.py --lender "Tata Capital"

Pools:   PAN_POOL_DIR   (default data/pan_pools)  holds pools.json plus one CSV per pool.
State:   PAN_STATE_FILE (default <pool dir>/.used_state.json)  remembers which PANs were handed out,
         so the CSVs themselves stay read-only (in Jenkins they come from a secret file).
A pool marked "reuse": true always returns its first PAN and is never marked used.
Exit codes: 0 ok, 2 lender has no pool, 3 pool exhausted.
"""
import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

LOW_WATERMARK = 5
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def _names(full_name):
    words = [re.sub(r"[^A-Za-z]", "", w) for w in full_name.split()]
    words = [w for w in words if w]
    if not words:
        return "TEST", "USER"
    return words[0].upper(), words[-1].upper() if len(words) > 1 else words[0].upper()


def _dob(value):
    m = re.fullmatch(r"(\d{2})-(\d{2})-(\d{4})", (value or "").strip())
    if not m:
        return {}
    return {"dob_day": str(int(m.group(1))), "dob_month": MONTHS[int(m.group(2)) - 1], "dob_year": m.group(3)}


def pick(lender, pool_dir, state_file):
    pools = json.loads((pool_dir / "pools.json").read_text())
    cfg = pools.get(lender)
    if not cfg or not cfg.get("file"):
        raise LookupError("no PAN pool configured for lender '%s'" % lender)

    rows = [r for r in csv.DictReader((pool_dir / cfg["file"]).open()) if not (r.get("note") or "").startswith("INVALID")
            and PAN_RE.match((r.get("pan") or "").strip())]
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    # a pool file can be shared by several lenders (Mirae uses the Tata Capital list) — track per file
    used = set(state.get(cfg["file"], []))
    free = [r for r in rows if r["pan"].strip() not in used]

    if cfg.get("reuse"):
        chosen = rows[0] if rows else None
    else:
        chosen = free[0] if free else None
    if chosen is None:
        raise RuntimeError("PAN pool '%s' is exhausted" % cfg["file"])

    if not cfg.get("reuse"):
        used.add(chosen["pan"].strip())
        state[cfg["file"]] = sorted(used)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state, indent=2))
        remaining = len(free) - 1
    else:
        remaining = None

    first, last = _names(chosen["full_name"])
    out = {"pan": chosen["pan"].strip(), "first_name": first, "last_name": last,
           "remaining_in_pool": remaining, "pool": cfg["file"]}
    out.update(_dob(chosen.get("dob_dd_mm_yyyy")))
    if (chosen.get("gender") or "").upper() in ("MALE", "FEMALE"):
        out["gender"] = chosen["gender"].upper()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lender", required=True)
    args = ap.parse_args()
    pool_dir = Path(os.environ.get("PAN_POOL_DIR", Path(__file__).resolve().parent.parent / "data" / "pan_pools"))
    state_file = Path(os.environ.get("PAN_STATE_FILE", pool_dir / ".used_state.json"))
    try:
        res = pick(args.lender, pool_dir, state_file)
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 3
    if res["remaining_in_pool"] is not None and res["remaining_in_pool"] < LOW_WATERMARK:
        print("WARNING: only %d PAN(s) left in %s" % (res["remaining_in_pool"], res["pool"]), file=sys.stderr)
    print(json.dumps(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
