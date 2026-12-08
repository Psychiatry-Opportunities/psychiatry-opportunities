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


def meeting_dates(it):
    s, e = d(it.get("start_date")), d(it.get("end_date"))
    if not s:
        return ""
    if not e or e == s:
        return f"{s:%b} {s.day}, {s.year}"
    if (s.year, s.month) == (e.year, e.month):
        return f"{s:%b} {s.day}–{e.day}, {s.year}"
    if s.year == e.year:
        return f"{s:%b} {s.day} – {e:%b} {e.day}, {s.year}"
    return f"{fmt(s)} – {fmt(e)}"


def clip(text, n=170):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",;") + "…"


def detail_line(it):
    """Second line under each bullet: full organizer, place and meeting dates, or an award's short description."""
    if it["kind"] == "conference":
        bits = [it.get("organization"), it.get("location"), meeting_dates(it)]
    else:
        desc = "; ".join(x for x in (it.get("focus"), it.get("benefits")) if x)
        bits = [it.get("organization"), clip(desc, 120)]
    return " · ".join(esc(b) for b in bits if b)


def bullet(date, it, x):
    """Short line (bold date, linked name, detail) with the full details underneath."""
    url = it.get("url") or ""
    name = (f'<a href="{esc(url)}" style="color:{LINK};text-decoration:none">{esc(it["name"])}</a>'
            if url.startswith("http") else esc(it["name"]))
    extra = [esc(x["label"].lower())] if x.get("label") else []
    if x.get("time"):
        extra.append(esc(x["time"]))
    tail = f" ({', '.join(extra)})" if extra else ""
    sub = detail_line(it)
    sub_html = f'<br><span style="font-size:14px;color:{MUTED}">{sub}</span>' if sub else ""
    return (f'<li style="margin:0 0 12px"><b style="color:{INK};font-weight:600">{short_date(date)}</b> · {name}'
            f'<span style="color:{MUTED}">{tail}</span>{sub_html}</li>')


def section(lead, rows):
    return (f'<p style="margin:22px 0 8px"><b style="font-weight:600">{lead}</b></p>'
            f'<ul style="margin:0;padding-left:20px">{"".join(rows)}</ul>')


def build(today, cfg):
    """Smart Brevity style, neutral voice, no signature."""
    due, opening, added = collect(today, cfg)
    site = cfg["site_url"]
    soon = [t for t in due if (t[0] - today).days <= 30]
    later = [t for t in due if (t[0] - today).days > 30]
    n = len(soon)
    headline = (f"{n} deadline{'s' if n != 1 else ''} in the next 30 days" if n
                else "No deadlines in the next 30 days")

    parts = [f'<p style="margin:0 0 6px;color:{MUTED}">A monthly newsletter with the upcoming deadlines for '
             f'psychiatry conferences and awards.</p>']
    if soon:
        parts.append(section("Deadlines due in the next 30 days", [bullet(*t) for t in soon]))
    if later:
        parts.append(section("Deadlines due in 30 to 60 days", [bullet(*t) for t in later]))
    if opening:
        parts.append(section("Opening this month", [bullet(*t) for t in opening]))
    if added:
        extra_new = max(0, len(added) - 8)
        added = sorted(added, key=lambda i: i.get("start_date") or "9999")[:8]
        parts.append(section("New on the list", [
            f'<li style="margin:0 0 12px"><a href="{esc(i.get("url"))}" style="color:{LINK};text-decoration:none">'
            f'{esc(i["name"])}</a><br><span style="font-size:14px;color:{MUTED}">{detail_line(i)}</span></li>'
            for i in added]))
        if extra_new:
            parts.append(f'<p style="margin:0;font-size:14px;color:{MUTED}">…and {extra_new} more on '
                         f'<a href="{esc(site)}" style="color:{LINK}">the site</a>.</p>')
    parts.append(f'<p style="margin:22px 0 0"><b style="font-weight:600">Go deeper:</b> <a href="{esc(site)}" '
                 f'style="color:{LINK}">all listings, filters and a calendar feed</a></p>')

    body = (f'<div style="font-family:{FONT};color:{INK};font-size:16px;line-height:1.55;max-width:560px">'
            f'<div style="font-weight:600;font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:{INK}">'
            f'<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:{ACCENT};margin-right:7px"></span>'
            f'{esc(cfg["name"])} · {today:%B %Y}</div>'
            f'<div style="font-weight:400;font-size:28px;line-height:1.15;letter-spacing:-.01em;margin:18px 0 10px">{headline}</div>'
            + "".join(parts) +
            f'<p style="margin:28px 0 0;padding-top:14px;border-top:1px solid #e8e8e9;font-size:13px;color:{MUTED}">'
            'Please get in touch with any new opportunities not yet listed.<br>'
            'This newsletter is shared by Daniel Heringer, a psychiatry resident in Cleveland, OH.<br>'
            'Dates are checked monthly against each organizer\'s own page. Confirm on the official site before you submit.</p></div>')

    subject = headline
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
    ap.add_argument("cmd", choices=["build", "draft", "schedule", "cancel"])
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
    if a.cmd == "draft":
        res = kit("POST", "/broadcasts", {
            "subject": "[TEST] " + meta["subject"], "preview_text": meta["preview_text"], "content": body,
            "description": f"Test draft {today:%Y-%m}", "public": False})
        print(f"DRAFT_ID={res.get('broadcast', {}).get('id')} (saved as a draft in Kit, not sent)")
        return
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
