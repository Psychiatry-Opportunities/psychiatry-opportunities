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
import re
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


ACCENT = "#556cdb"         # fills and large text
LINK = "#4a5fd0"           # small text links (passes contrast on white)
INK, MUTED = "#333333", "#686868"
FONT = "'Albert Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def short_date(date):
    return f"{date:%b} {date.day}"


def bullet(date, it, x):
    """One Smart Brevity bullet: bold date, linked name, the detail that matters."""
    url = it.get("url") or ""
    name = (f'<a href="{esc(url)}" style="color:{LINK};text-decoration:none">{esc(it["name"])}</a>'
            if url.startswith("http") else esc(it["name"]))
    extra = [esc(x["label"].lower() if x.get("label") else "")] if x.get("label") else []
    if x.get("time"):
        extra.append(esc(x["time"]))
    tail = f" ({', '.join(extra)})" if extra else ""
    return f'<li style="margin:0 0 7px"><b style="color:{INK};font-weight:600">{short_date(date)}</b> · {name}<span style="color:{MUTED}">{tail}</span></li>'


def section(lead, rows):
    return (f'<p style="margin:20px 0 6px"><b style="font-weight:600">{lead}</b></p>'
            f'<ul style="margin:0;padding-left:20px">{"".join(rows)}</ul>')


def build(today, cfg):
    """Axios Smart Brevity style: one headline, bold lead-ins, short bullets, neutral voice, no signature."""
    due, opening, added = collect(today, cfg)
    site = cfg["site_url"]
    soon = [t for t in due if (t[0] - today).days <= 30]
    later = [t for t in due if (t[0] - today).days > 30]
    within14 = sum(1 for t in due if (t[0] - today).days <= 14)

    if soon:
        headline = f"{len(soon)} deadline{'s' if len(soon) != 1 else ''} in the next 30 days"
    elif due:
        headline = f"{len(due)} deadline{'s' if len(due) != 1 else ''} in the next {cfg['newsletter']['window_days']} days"
    else:
        headline = "No deadlines in the next two months"
    if due:
        first_date, first_it, first_x = due[0]
        what = f"{first_it['name']}{' ' + first_x['label'].lower() if first_x.get('label') else ''}"
        why = (f"{within14} close in the next two weeks, starting with {esc(what)} on {short_date(first_date)}."
               if within14 > 1 else f"The next one is {esc(what)} on {short_date(first_date)}.")
    else:
        why = "A quiet stretch. New calls usually open in the next few weeks."

    parts = [f'<p style="margin:0 0 14px"><b style="font-weight:600">Why it matters:</b> {why}</p>']
    if soon:
        parts.append(section("Due soon:", [bullet(*t) for t in soon]))
    if later:
        parts.append(section("On deck:", [bullet(*t) for t in later]))
    if opening:
        parts.append(section("Opening:", [bullet(*t) for t in opening]))
    if added:
        parts.append(section("New on the list:", [
            f'<li style="margin:0 0 6px"><a href="{esc(i.get("url"))}" style="color:{LINK};text-decoration:none">'
            f'{esc(i["name"])}</a>{" · " + esc(i["organization"]) if i.get("organization") else ""}</li>' for i in added]))
    parts.append(f'<p style="margin:20px 0 0"><b style="font-weight:600">Go deeper:</b> <a href="{esc(site)}" style="color:{LINK}">'
                 f'all listings, filters and a calendar feed</a></p>')

    words = len(re.sub(r"<[^>]+>", " ", "".join(parts)).split())
    minutes = max(1, round(words / 200))
    body = (f'<div style="font-family:{FONT};color:{INK};font-size:16px;line-height:1.55;max-width:560px">'
            f'<div style="font-weight:600;font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:{INK}">'
            f'<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:{ACCENT};margin-right:7px"></span>'
            f'{esc(cfg["name"])}</div>'
            f'<div style="font-size:13px;color:{MUTED};margin:4px 0 22px">{today:%B %Y} · {minutes}-minute read</div>'
            f'<div style="font-weight:400;font-size:28px;line-height:1.15;letter-spacing:-.01em;margin:0 0 14px">{headline}</div>'
            + "".join(parts) +
            f'<p style="margin:28px 0 0;padding-top:14px;border-top:1px solid #e8e8e9;font-size:13px;color:{MUTED}">'
            'Dates are checked monthly against each organizer\'s own page. Confirm on the official site before you submit.</p></div>')

    subject = headline[0].upper() + headline[1:]
    preview = (f"Next up: {due[0][1]['name']}{' ' + due[0][2]['label'].lower() if due[0][2].get('label') else ''}, "
               f"{short_date(due[0][0])}") if due else "This month's psychiatry opportunities"
    OUT.mkdir(exist_ok=True)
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
