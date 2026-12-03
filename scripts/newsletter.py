"""Monthly newsletter: build it from the data, schedule it in Kit, or cancel it.

  python scripts/newsletter.py build [--today YYYY-MM-DD]     -> newsletter/YYYY-MM.html + .json (subject etc.)
  python scripts/newsletter.py schedule [--today ...]         -> creates a scheduled Kit broadcast (needs KIT_API_KEY)
  python scripts/newsletter.py cancel BROADCAST_ID            -> unschedules it (turns it back into a draft)

The email lists: deadlines in the next N days, applications opening soon, and listings added since last month.
"""
import argparse
import datetime as dt
import html
import json
import os
import sys
from zoneinfo import ZoneInfo

import requests

from common import ROOT, current_items, d, fmt, load_config, load_items, next_deadline

KIT = "https://api.kit.com/v4"
OUT = ROOT / "newsletter"


def esc(s):
    return html.escape(str(s or ""))


def collect(today, cfg):
    items = current_items(load_items())
    window = cfg["newsletter"]["window_days"]
    due, opening, added = [], [], []
    for it in items:
        nd = next_deadline(it, today)
        if nd and (nd - today).days <= window:
            x = next(x for x in it["deadlines"] if x.get("type") == "deadline" and x["date"] == nd.isoformat())
            due.append((nd, it, x))
        for x in it.get("deadlines", []):
            if x.get("type") == "opens" and 0 <= (d(x["date"]) - today).days <= 31:
                opening.append((d(x["date"]), it, x))
        if it.get("added") and (today - d(it["added"])).days <= 35:
            added.append(it)
    return sorted(due, key=lambda t: t[0]), sorted(opening, key=lambda t: t[0]), added


def row(date, it, x, verb):
    label = f" ({esc(x['label'])})" if x.get("label") else ""
    when = f"{verb} {fmt(date)}" + (f", {esc(x['time'])}" if x.get("time") else "")
    url = it.get("url") or ""
    name = f'<a href="{esc(url)}" style="color:#1f4e4a">{esc(it["name"])}</a>' if url.startswith("http") else esc(it["name"])
    return (f'<tr><td style="padding:8px 0;border-bottom:1px solid #e2ddd1"><strong>{name}</strong>{label}<br>'
            f'<span style="color:#5d6662;font-size:14px">{esc(it.get("organization"))} · {when}</span></td></tr>')


def build(today, cfg):
    due, opening, added = collect(today, cfg)
    site = cfg["site_url"]
    month = f"{today:%B %Y}"
    parts = [f'<p style="font-size:16px">Here is what is coming up for psychiatry residents. Each listing links to '
             f'the organizer\'s own page, and dates are re-checked every month. Full list, filters and a calendar feed: '
             f'<a href="{esc(site)}" style="color:#1f4e4a">{esc(site)}</a></p>']
    if due:
        parts.append(f'<h2 style="font-family:Georgia,serif;font-size:20px;margin:24px 0 4px">Deadlines in the next '
                     f'{cfg["newsletter"]["window_days"]} days ({len(due)})</h2><table width="100%" cellspacing="0">'
                     + "".join(row(dd, it, x, "Due") for dd, it, x in due) + "</table>")
    if opening:
        parts.append('<h2 style="font-family:Georgia,serif;font-size:20px;margin:24px 0 4px">Opening this month</h2>'
                     '<table width="100%" cellspacing="0">' + "".join(row(dd, it, x, "Opens") for dd, it, x in opening) + "</table>")
    if added:
        parts.append('<h2 style="font-family:Georgia,serif;font-size:20px;margin:24px 0 4px">New on the list</h2><ul>'
                     + "".join(f'<li><a href="{esc(i.get("url"))}" style="color:#1f4e4a">{esc(i["name"])}</a>'
                               f' · {esc(i.get("organization"))}</li>' for i in added) + "</ul>")
    parts.append('<p style="color:#5d6662;font-size:13px;margin-top:28px">Always confirm details on the official '
                 'site before you submit. Know an opportunity that is missing? Reply to this email.</p>')
    subject = f"{cfg['name']}, {month}: {len(due)} deadline{'s' if len(due) != 1 else ''} coming up"
    preview = ", ".join(it["name"] for _, it, _ in due[:3]) or "This month's psychiatry opportunities"
    OUT.mkdir(exist_ok=True)
    body = "\n".join(parts)
    (OUT / f"{today:%Y-%m}.html").write_text(body, encoding="utf-8")
    meta = {"subject": subject, "preview_text": preview, "due": len(due), "opening": len(opening), "added": len(added)}
    (OUT / f"{today:%Y-%m}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return body, meta


def kit(method, path, body=None):
    key = os.environ.get("KIT_API_KEY")
    if not key:
        sys.exit("KIT_API_KEY is not set")
    r = requests.request(method, KIT + path, json=body, timeout=30,
                         headers={"X-Kit-Api-Key": key, "Accept": "application/json"})
    if r.status_code >= 400:
        sys.exit(f"Kit API {method} {path} failed: HTTP {r.status_code} {r.text[:500]}")
    return r.json()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "schedule", "cancel"])
    ap.add_argument("broadcast_id", nargs="?")
    ap.add_argument("--today")
    ap.add_argument("--send-at", dest="send_at", help="ISO send time; cancel does nothing after it")
    a = ap.parse_args()
    cfg = load_config()
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    if a.cmd == "cancel":
        if a.send_at and dt.datetime.fromisoformat(a.send_at) <= dt.datetime.now(dt.timezone.utc):
            print("already sent; nothing to cancel")
            return
        kit("PUT", f"/broadcasts/{a.broadcast_id}", {"send_at": None})
        print(f"broadcast {a.broadcast_id} unscheduled")
        return
    body, meta = build(today, cfg)
    print(json.dumps(meta))
    if a.cmd == "schedule":
        if meta["due"] == 0 and meta["added"] == 0:
            print("nothing to send this month; skipping")
            return
        send_day = dt.date(today.year, today.month, cfg["newsletter"]["send_day"])
        if send_day <= today:
            send_day = today + dt.timedelta(days=cfg["newsletter"]["preview_days"])
        send_at = dt.datetime.combine(send_day, dt.time(9, 0), ZoneInfo(cfg["timezone"]))
        res = kit("POST", "/broadcasts", {
            "subject": meta["subject"], "preview_text": meta["preview_text"], "content": body,
            "description": f"Monthly digest {today:%Y-%m}", "public": False,
            "published_at": dt.datetime.now(dt.timezone.utc).isoformat(), "send_at": send_at.isoformat(),
            "subscriber_filter": [{"all": [], "any": [], "none": []}]})
        bid = res.get("broadcast", {}).get("id")
        print(f"BROADCAST_ID={bid}")
        print(f"SEND_AT={send_at:%A %B %d, %I:%M %p %Z}")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"broadcast_id={bid}\nsend_at={send_at:%A %B %d, %I:%M %p %Z}\nsend_at_iso={send_at.isoformat()}\n")


if __name__ == "__main__":
    main()
