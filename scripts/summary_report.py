#!/usr/bin/env python3
"""
One email for the whole daily run: a lender x step status matrix, then the failure details per lender.

  python scripts/summary_report.py --results results --out results/summary_email.html [--build-url URL]

Reads results/<lender>/journey_report.json written by libraries/failure_reporter.py. A lender folder with
start_error.txt (and no report) is shown as "could not start".
"""
import argparse
import html
import json
import sys
from datetime import datetime
from pathlib import Path

e = html.escape
STEPS = ["Form submitted", "Lender selected", "KYC", "Mandate", "Down payment", "Selfie", "Additional information"]
SHORT = {"Form submitted": "Form", "Lender selected": "Lender", "KYC": "KYC", "Mandate": "Mandate",
         "Down payment": "Down payment", "Selfie": "Selfie", "Additional information": "Add. info"}
CELL = {"PASSED": ("#1b7f3b", "#e8f5ec", "&#10003;"), "FAILED": ("#c62828", "#fdecea", "&#10007;"),
        "NOT RUN": ("#7b8794", "#f4f5f7", "&ndash;")}


def _mask(pan):
    return pan[:5] + "****" + pan[-1:] if pan and len(pan) == 10 else (pan or "-")


def _fmt(secs):
    return "%d:%02d" % divmod(int(secs or 0), 60)


def _load(results):
    rows = []
    for d in sorted(p for p in results.iterdir() if p.is_dir()):
        rep, err = d / "journey_report.json", d / "start_error.txt"
        if rep.exists():
            rows.append({"dir": d.name, "report": json.loads(rep.read_text())})
        elif err.exists():
            rows.append({"dir": d.name, "start_error": err.read_text().strip()})
    return rows


def _status(row):
    if "start_error" in row:
        return "FAILED"
    return "PASSED" if row["report"]["status"] == "PASS" and not any(
        s["status"] == "FAILED" for s in row["report"]["steps"]) else "FAILED"


def _name(row):
    r = row.get("report")
    return (r["meta"].get("lender") if r else None) or row["dir"].replace("_", " ").title()


def build(results, build_url=""):
    rows = _load(results)
    # keep the order the lenders ran in (folder names are sorted, so honour an optional order file)
    order = results / "lender_order.txt"
    if order.exists():
        want = [x.strip() for x in order.read_text().splitlines() if x.strip()]
        rows.sort(key=lambda r: want.index(r["dir"]) if r["dir"] in want else 99)

    passed = sum(1 for r in rows if _status(r) == "PASSED")
    total = len(rows)
    all_ok = total > 0 and passed == total
    head_col = "#1b7f3b" if all_ok else "#c62828"

    th = "".join("<td style='text-align:center'>%s</td>" % e(SHORT[s]) for s in STEPS)
    body = ""
    for r in rows:
        ok = _status(r) == "PASSED"
        name = "<b>%s</b>" % e(_name(r))
        if "start_error" in r:
            body += ("<tr style='border-bottom:1px solid #eee'><td>%s</td><td colspan='%d' style='color:#c62828'>"
                     "Could not start: %s</td><td></td><td style='color:#c62828;font-weight:bold'>FAILED</td></tr>"
                     % (name, len(STEPS) + 1, e(r["start_error"][:160])))
            continue
        rep = r["report"]
        by = {s["step"]: s for s in rep["steps"]}
        cells = ""
        for s in STEPS:
            fg, bg, sym = CELL[by.get(s, {"status": "NOT RUN"})["status"]]
            cells += "<td style='text-align:center;background:%s;color:%s;font-weight:bold'>%s</td>" % (bg, fg, sym)
        body += ("<tr style='border-bottom:1px solid #eee'><td>%s<div style='font-size:11px;color:#7b8794'>%s</div></td>"
                 "<td>%s</td>%s<td>%s</td><td style='color:%s;font-weight:bold'>%s</td></tr>" % (
                     name, e(_mask(rep["meta"].get("pan"))), e(rep["meta"].get("app_id") or "-"), cells,
                     _fmt(rep.get("duration_s")), "#1b7f3b" if ok else "#c62828", "PASSED" if ok else "FAILED"))

    details = ""
    for r in rows:
        if _status(r) == "PASSED":
            continue
        if "start_error" in r:
            details += _box(_name(r), "Could not start", e(r["start_error"][:400]), "", [])
            continue
        rep = r["report"]
        bad = next((s for s in rep["steps"] if s["status"] == "FAILED"), None)
        if bad:
            title = "Step %d &mdash; %s failed" % (STEPS.index(bad["step"]) + 1, e(bad["step"]))
            msg = (bad["error"].splitlines() or [""])[0]
        else:
            title = "Failed outside the seven steps (stage: %s)" % e(rep.get("last_stage") or "start")
            msg = (rep.get("what", "").splitlines() or [""])[0]
        details += _box(_name(r), title, e(msg[:400]),
                        "<div><b>Why:</b> %s</div><div><b>Page:</b> %s</div>" % (
                            e(rep["why"]["headline"]), e(rep["where"]["page_url"] or "-")),
                        rep.get("api_failures", []))

    when = datetime.now().strftime("%a %d %b %Y, %I:%M %p")
    link = (" &middot; <a href='%s'>Open build</a>" % e(build_url)) if build_url else ""
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Daily lender E2E</title></head>"
        "<body style='margin:0;background:#f4f5f7;font-family:Arial,Helvetica,sans-serif;color:#1f2933'>"
        "<table width='100%%' cellpadding='0' cellspacing='0'><tr><td align='center' style='padding:24px 12px'>"
        "<table width='760' cellpadding='0' cellspacing='0' style='background:#fff;border:1px solid #e1e4e8;"
        "border-radius:8px'><tr><td style='padding:20px 24px;border-bottom:1px solid #e1e4e8'>"
        "<div style='font-size:18px;font-weight:bold'>Daily lender E2E &middot; "
        "<span style='color:%s'>%d of %d passed</span></div>"
        "<div style='font-size:13px;color:#52606d;margin-top:4px'>%s &middot; UAT%s</div></td></tr>"
        "<tr><td style='padding:16px 24px'><table width='100%%' cellpadding='7' cellspacing='0' "
        "style='font-size:12px;border-collapse:collapse'><tr style='background:#f0f2f5;font-weight:bold'>"
        "<td>Lender</td><td>App ID</td>%s<td>Time</td><td>Result</td></tr>%s</table></td></tr>%s"
        "<tr><td style='padding:14px 24px;border-top:1px solid #e1e4e8;font-size:12px;color:#52606d'>"
        "Each lender's full report and failed-API cURL file are attached.</td></tr></table></td></tr></table>"
        "</body></html>" % (head_col, passed, total, when, link, th, body, details))


def _box(lender, title, msg, extra, apis):
    api = ""
    if apis:
        api = "<div style='margin-top:6px'><b>Failed API calls:</b> %s</div>" % e("; ".join(
            "%s %s -> %s" % (a["m"], a["u"][:70], a["s"] or "ERR") for a in apis[:5]))
    return ("<tr><td style='padding:0 24px 16px'><div style='background:#fdecea;border-left:4px solid #c62828;"
            "padding:12px 14px;font-size:13px;line-height:1.6'><div style='font-weight:bold'>%s</div>"
            "<div style='font-weight:bold;margin:2px 0 4px'>%s</div><div><b>Error:</b> <code>%s</code></div>%s%s"
            "</div></td></tr>" % (e(lender), title, msg, extra, api))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="results/summary_email.html")
    ap.add_argument("--build-url", default="")
    a = ap.parse_args()
    out = Path(a.out)
    out.write_text(build(Path(a.results), a.build_url))
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
