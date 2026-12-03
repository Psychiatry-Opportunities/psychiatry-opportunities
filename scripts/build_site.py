"""Build the static site into dist/: index.html (data embedded), data.json, calendar.ics.

Usage: python scripts/build_site.py
"""
import datetime as dt
import hashlib
import html
import json
import shutil

from common import ROOT, current_items, load_config, load_items

DIST = ROOT / "dist"

PUBLIC_FIELDS = ["id", "kind", "name", "series", "edition", "organization", "start_date", "end_date", "location",
                 "deadlines", "deadline_estimate", "deadline_recurring", "no_abstracts", "url", "eligibility",
                 "audience", "focus", "benefits", "img", "img_note", "notes", "last_verified"]


def public(item):
    return {k: item.get(k) for k in PUBLIC_FIELDS if item.get(k) not in (None, [], "")}


def ics_escape(s):
    return s.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def build_ics(items, cfg):
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{cfg['name']}//EN", "CALSCALE:GREGORIAN",
             f"X-WR-CALNAME:{ics_escape(cfg['name'])} deadlines", "X-PUBLISHED-TTL:PT12H"]
    cutoff = dt.date.today() - dt.timedelta(days=60)
    for it in items:
        for x in it.get("deadlines", []):
            if x.get("note") or x["type"] not in ("deadline", "opens"):
                continue
            day = dt.date.fromisoformat(x["date"])
            if day < cutoff:
                continue
            what = "Deadline" if x["type"] == "deadline" else "Opens"
            label = f" ({x['label']})" if x.get("label") else ""
            uid = hashlib.sha1(f"{it['id']}|{x['type']}|{x['date']}|{x.get('label')}".encode()).hexdigest()[:20]
            desc = f"{it.get('organization') or ''}\n{it.get('url') or ''}\nTime as posted: {x.get('time', 'not given')}"
            lines += ["BEGIN:VEVENT", f"UID:{uid}@psychiatry-opportunities", f"DTSTAMP:{now}",
                      f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + dt.timedelta(days=1):%Y%m%d}",
                      f"SUMMARY:{ics_escape(f'{what}: {it['name']}{label}')}",
                      f"DESCRIPTION:{ics_escape(desc)}"]
            if it.get("url"):
                lines.append(f"URL:{it['url']}")
            lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def main():
    cfg = load_config()
    items = current_items(load_items())
    DIST.mkdir(exist_ok=True)
    data = [public(i) for i in items]
    built = dt.date.today().isoformat()
    (DIST / "data.json").write_text(json.dumps({"built": built, "items": data}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    (DIST / "calendar.ics").write_text(build_ics(items, cfg), encoding="utf-8", newline="")
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    page = (page.replace("{{NAME}}", html.escape(cfg["name"]))
                .replace("{{TAGLINE}}", html.escape(cfg["tagline"]))
                .replace("{{FOUNDER}}", html.escape(cfg.get("founder") or ""))
                .replace("{{BUILT}}", built)
                .replace("{{CONFIG}}", json.dumps({k: cfg.get(k) or "" for k in
                                                   ("site_url", "tip_form_url", "newsletter_signup_url", "github_owner", "repo")}))
                .replace("{{DATA}}", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
    (DIST / "index.html").write_text(page, encoding="utf-8")
    shutil.copy(ROOT / "site" / "favicon.svg", DIST / "favicon.svg")
    print(f"built {len(data)} items into {DIST}")


if __name__ == "__main__":
    main()
