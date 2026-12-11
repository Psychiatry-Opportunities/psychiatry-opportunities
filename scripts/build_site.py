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


ARCHIVE_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<link rel="icon" href="{root}favicon.svg" type="image/svg+xml">
<link href="https://fonts.googleapis.com/css2?family=Albert+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>body{{margin:0;background:#f8f8fa;color:#333;font:400 16px/1.55 "Albert Sans",-apple-system,"Segoe UI",Roboto,Arial,sans-serif}}
a{{color:#4a5fd0}}.top{{background:#fff;border-bottom:1px solid #e8e8e9}}.wrap{{max-width:760px;margin:0 auto;padding:0 24px}}
.top .wrap{{display:flex;justify-content:space-between;align-items:center;height:64px}}
.brand{{font-weight:700;font-size:18px;color:#333;text-decoration:none;display:flex;gap:8px;align-items:center}}
.brand i{{width:10px;height:10px;border-radius:2px;background:#556cdb;display:inline-block}}
.card{{background:#fff;border:1px solid #e8e8e9;border-radius:8px;padding:30px 32px;margin:28px 0}}
h1{{font-weight:400;font-size:34px;letter-spacing:-.02em;margin:36px 0 6px}}.muted{{color:#686868}}
.btn{{display:inline-block;background:#556cdb;color:#fff;text-decoration:none;border-radius:6px;padding:10px 18px;font-weight:500}}
ul.issues{{list-style:none;padding:0}}ul.issues li{{background:#fff;border:1px solid #e8e8e9;border-radius:8px;padding:14px 18px;margin:0 0 10px}}
ul.issues a{{text-decoration:none;font-weight:500;font-size:17px}}
.back{{display:inline-flex;align-items:center;gap:6px;margin:28px 0 0;padding:8px 14px;border:1px solid #333;border-radius:6px;background:#fff;color:#333;text-decoration:none;font-weight:500;font-size:15px}}
.back:hover{{border-color:#4a5fd0;color:#4a5fd0}}</style></head><body>
<div class="top"><div class="wrap"><a class="brand" href="{root}"><i></i>{name}</a><a href="{root}newsletter/">Newsletter</a></div></div>
<div class="wrap"><a class="back" href="{root}">&larr; Back to all opportunities</a><div id="thanks" style="display:none;background:#eef0fb;border:1px solid #d9def7;border-radius:8px;padding:14px 18px;margin:28px 0 0"><b>You're subscribed.</b> Check your inbox for a confirmation email from Kit (look in Promotions or Spam too). The next issue arrives on the 5th. In the meantime, you can read the latest issue below.</div><script>if(new URLSearchParams(location.search).has("subscribed"))document.getElementById("thanks").style.display="block";</script>{content}<p style="margin:30px 0 50px">{signup}</p></div></body></html>"""


def build_archive(cfg):
    """dist/newsletter/: one page per sent issue (from archive/) plus an index."""
    src = ROOT / "archive"
    out = DIST / "newsletter"
    out.mkdir(exist_ok=True)
    signup = (f'<a class="btn" href="{html.escape(cfg["newsletter_signup_url"])}">Get the monthly email</a>'
              if cfg.get("newsletter_signup_url") else "")
    issues = []
    for f in sorted(src.glob("*.html"), reverse=True):
        month = f.stem
        meta = json.loads((src / f"{month}.json").read_text()) if (src / f"{month}.json").exists() else {}
        label = dt.date.fromisoformat(month + "-01").strftime("%B %Y")
        subject = meta.get("subject", label)
        issues.append((month, label, subject))
        content = (f'<h1>{label}</h1><p class="muted">{html.escape(subject)}</p>'
                   f'<div class="card">{f.read_text(encoding="utf-8")}</div>'
                   f'<p><a href="./">All issues</a></p>')
        (out / f"{month}.html").write_text(ARCHIVE_PAGE.format(title=f"{label} · {cfg['name']}", root="../",
                                           name=html.escape(cfg["name"]), content=content, signup=signup), encoding="utf-8")
    items = "".join(f'<li><a href="{m}.html">{l}</a><br><span class="muted">{html.escape(s)}</span></li>' for m, l, s in issues)
    latest = f'<p><a href="{issues[0][0]}.html">Read the latest issue</a></p>' if issues else ""
    content = (f'<h1>Newsletter</h1><p class="muted">A monthly email with the upcoming deadlines for psychiatry '
               f'conferences and awards.</p>{latest}<ul class="issues">{items}</ul>')
    (out / "index.html").write_text(ARCHIVE_PAGE.format(title=f"Newsletter · {cfg['name']}", root="../",
                                    name=html.escape(cfg["name"]), content=content, signup=signup), encoding="utf-8")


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
    build_archive(cfg)
    print(f"built {len(data)} items into {DIST}")


if __name__ == "__main__":
    main()
