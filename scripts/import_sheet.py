"""One-time import: Google Sheet export (.xlsx) -> data/conferences.yaml, data/awards.yaml, data/REVIEW.md.

Keeps every original text value (raw_*) next to the parsed fields, so nothing is lost
if the parser misreads a cell. Anything ambiguous is listed in REVIEW.md, not guessed.

Usage: python scripts/import_sheet.py source/master_sheet_2026-12-02.xlsx
"""
import datetime as dt
import re
import sys
from collections import Counter
from pathlib import Path

import openpyxl
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

MONTHS = {m.lower(): i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


def month_num(token):
    t = token.lower().rstrip(".")
    if t.startswith("sept"):
        t = "sep"
    return MONTHS.get(t[:3]) if t[:3] in MONTHS else None


def year4(y):
    y = int(y)
    return y + 2000 if y < 100 else y


def safe_date(y, m, d):
    try:
        return dt.date(y, m, d)
    except (ValueError, TypeError):
        return None


MON = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
DATE_PATTERNS = [
    # 17-Sep-25 / 22-Sep-2026
    (re.compile(rf"\b(\d{{1,2}})-{MON}-(\d{{2,4}})\b", re.I), lambda m: safe_date(year4(m[3]), month_num(m[2]), int(m[1]))),
    # 2026-Mar-10
    (re.compile(rf"\b(\d{{4}})-{MON}-(\d{{1,2}})\b", re.I), lambda m: safe_date(int(m[1]), month_num(m[2]), int(m[3]))),
    # Mar 15, 2027 / December 5 2025 / april 15 2026
    (re.compile(rf"\b{MON} (\d{{1,2}}),? (\d{{4}})\b", re.I), lambda m: safe_date(int(m[3]), month_num(m[1]), int(m[2]))),
    # 2026-04-03 (ISO)
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), lambda m: safe_date(int(m[1]), int(m[2]), int(m[3]))),
]
LABEL_WORDS = ["Late-breaking posters", "Late-breaking", "Late Posters", "Undergraduate orals/posters", "Orals/Posters",
               "Posters/Orals", "Posters", "Symposia", "Workshops", "General Session"]
TIME = re.compile(r"\d{1,2}(?::\d{2})?\s*(?:am|pm)\s*[A-Z]{2,4}|\d{2}:\d{2}\s*[A-Z]{3,4}", re.I)
MONTH_ONLY = re.compile(rf"\b{MON}-(\d{{2}})\b(?!-)", re.I)  # Oct-26 (Estimated)


def cell_text(v):
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    return re.sub(r"\s+", " ", str(v)).strip()


def extract_deadlines(raw):
    """Return list of {date, label} found in a free-text deadline cell, plus an estimate if only a month is given."""
    found = []
    if not raw:
        return found, None
    for segment in re.split(r";", raw):
        seg = segment.strip()
        hits = []
        for pat, conv in DATE_PATTERNS:
            for m in pat.finditer(seg):
                d = conv(m)
                if d and not any(h[0] <= m.start() < h[1] for h in hits):
                    hits.append((m.start(), m.end(), d))
        for start, end, d in sorted(hits):
            before = seg[max(0, start - 30):start].lower()
            cues = [(m.start(), m.group(0)) for m in re.finditer(r"open|end|until|due|close|deadline|notif|selection|announce", before)]
            last_cue = cues[-1][1] if cues else ""
            if last_cue == "open" or re.match(r"\s*(to|–)\s", seg[end:end + 5]):
                kind = "opens"
            elif last_cue in ("notif", "selection", "announce"):
                kind = "notification"
            else:
                kind = "deadline"
            label = next((k for k in LABEL_WORDS if k.lower() in seg.lower()), None)
            t = TIME.search(seg[end:end + 25])
            entry = {"date": d.isoformat(), "type": kind, "label": label}
            if t:
                entry["time"] = t.group(0)
            if seg[max(0, start - 1):start] == "~" or "tba" in seg[end:end + 12].lower():
                entry["tentative"] = True
            if "recommendation" in before:
                entry["label"] = "Recommendation letters"
            if re.search(r"\b(was|closed|passed)\b", seg.lower()) and kind == "deadline":
                entry["note"] = "past cycle"
            found.append(entry)
    estimate = None
    if not found:
        m = MONTH_ONLY.search(raw)
        if m and month_num(m[1]):
            estimate = f"{year4(m[2])}-{month_num(m[1]):02d}"
    return found, estimate


RANGE = [
    # Apr 30–May 2, 2026
    re.compile(rf"{MON}\s*(\d{{1,2}})\s*[–-]\s*{MON}\s*(\d{{1,2}}),?\s*(\d{{4}})", re.I),
    # March 2–6, 2026 / August-17-18, 2026
    re.compile(rf"{MON}[\s-]*(\d{{1,2}})\s*[–-]\s*(\d{{1,2}}),?\s*(\d{{4}})", re.I),
]


def parse_range(text):
    m = RANGE[0].search(text)
    if m:
        y = int(m[5])
        return safe_date(y, month_num(m[1]), int(m[2])), safe_date(y, month_num(m[3]), int(m[4]))
    m = RANGE[1].search(text)
    if m:
        y, mo = int(m[4]), month_num(m[1])
        return safe_date(y, mo, int(m[2])), safe_date(y, mo, int(m[3]))
    return None, None


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def series_and_year(name):
    m = re.match(r"^(.*?)\s*(?:'(\d{2})|(\d{4}))\s*$", name)
    if m:
        return m[1].strip(), year4(m[2] or m[3])
    return name.strip(), None


def import_conferences(ws, review):
    items, seen = [], Counter()
    for row in ws.iter_rows(min_row=2, values_only=True):
        name = cell_text(row[0])
        if not name:
            continue
        org, dates_raw, _start, loc, dl_raw, url, status_raw = (cell_text(v) for v in row[1:8])
        series, edition = series_and_year(name)
        start, end = parse_range(dates_raw)
        if edition is None and start:
            edition = start.year
        deadlines, estimate = extract_deadlines(dl_raw)
        item_id = slug(f"{series}-{edition}") if edition else slug(series)
        seen[item_id] += 1
        flags = []
        if seen[item_id] > 1:
            flags.append("duplicate row in sheet (kept first)")
        if "cancel" in (dates_raw + status_raw).lower():
            flags.append("edition cancelled")
        if not start and "cancel" not in dates_raw.lower():
            flags.append(f"could not read event dates: {dates_raw!r}")
        if not deadlines and not estimate and not re.search(r"N/A", dl_raw):
            flags.append(f"no deadline date found: {dl_raw!r}")
        if estimate:
            flags.append(f"deadline is only an estimate ({estimate})")
        if not url:
            flags.append("no official link")
        if not org:
            flags.append("organization missing")
        item = {
            "id": item_id,
            "kind": "conference",
            "series": series,
            "edition": edition,
            "name": name,
            "organization": org or None,
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
            "location": loc or None,
            "deadlines": deadlines,
            "deadline_estimate": estimate,
            "no_abstracts": bool(re.search(r"N/A", dl_raw)),
            "url": url or None,
            "raw_dates": dates_raw,
            "raw_deadline": dl_raw,
            "raw_status": status_raw,
            "last_verified": None,  # the old "Last Checked" column was stamped without real checks
            "verified_by": None,
        }
        if seen[item_id] > 1:
            review.append((name, "Conferences", flags))
            continue
        items.append(item)
        if flags:
            review.append((name, "Conferences", flags))
    # Mark older editions of a series as superseded when a newer one exists
    latest = {}
    for it in items:
        if it["edition"]:
            latest[it["series"]] = max(latest.get(it["series"], 0), it["edition"])
    for it in items:
        it["superseded"] = bool(it["edition"] and latest.get(it["series"], 0) > it["edition"])
    return items


PGY = re.compile(r"PGY[- ]?(\d)(?:\s*(?:-|–|or|&|to)\s*(?:PGY[- ]?)?(\d))?(\+)?", re.I)


def audience_tags(text):
    t = text.lower()
    tags = []
    if "medical student" in t or "md or do program" in t:
        tags.append("medical students")
    if "resident" in t or "pgy" in t or "trainee" in t:
        tags.append("residents")
    if "fellow" in t:
        tags.append("fellows")
    if "early career" in t or "junior" in t or "faculty" in t:
        tags.append("early career")
    return tags


def import_awards(ws, review):
    items = []
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        name = cell_text(row[0])
        if not name or name == "Date":
            break  # rows below are an old, stale timeline table; not imported
        org, elig, focus, benefits, img, dl_raw, notes, url = (cell_text(v) for v in row[1:9])
        deadlines, estimate = extract_deadlines(dl_raw)
        recurring = None
        m = re.search(rf"{MON} (\d{{1,2}})\s*\(annually\)|~\s*{MON} (\d{{1,2}})\s*\(annually\)", dl_raw, re.I)
        if m:
            mon = m[1] or m[3]
            day = m[2] or m[4]
            recurring = f"{month_num(mon):02d}-{int(day):02d}"
        flags = []
        if not deadlines and not recurring:
            flags.append(f"no deadline date found: {dl_raw!r}" if dl_raw else "deadline missing")
        if recurring and not deadlines:
            flags.append(f"only a recurring date ({recurring}); next exact deadline not confirmed")
        if re.search(r"montior", name, re.I):
            flags.append("typo in name? ('Montior' -> 'Monitor')")
        if not elig and not focus:
            flags.append("looks like a link to a list page, not a single award")
        if "medical student" in elig.lower() and "resident" not in elig.lower():
            flags.append("medical students only - keep on a resident site?")
        if not url:
            flags.append("no official link")
        img_l = img.lower()
        item = {
            "id": slug(name)[:60],
            "kind": "award",
            "name": name,
            "organization": org or None,
            "eligibility": elig or None,
            "audience": audience_tags(elig),
            "focus": focus or None,
            "benefits": benefits or None,
            "img": "only" if "only" in img_l else ("no" if img_l.startswith("no") else ("yes" if img_l.startswith("yes") else None)),
            "img_note": img if img and not re.fullmatch(r"(?i)yes|imgs only", img) else None,
            "deadlines": deadlines,
            "deadline_recurring": recurring,
            "deadline_estimate": estimate,
            "notes": notes or None,
            "url": url or None,
            "raw_deadline": dl_raw,
            "last_verified": None,
            "verified_by": None,
        }
        items.append(item)
        if flags:
            review.append((name, "Awards", flags))
    return items


def main(xlsx):
    wb = openpyxl.load_workbook(xlsx)
    review = []
    conferences = import_conferences(wb["Conferences"], review)
    awards = import_awards(wb["Awards"], review)
    DATA.mkdir(exist_ok=True)
    header = "# Imported from the Google Sheet on {}. Edit through pull requests.\n".format(dt.date.today().isoformat())
    for fname, items in (("conferences.yaml", conferences), ("awards.yaml", awards)):
        with open(DATA / fname, "w", encoding="utf-8") as f:
            f.write(header)
            yaml.safe_dump(items, f, sort_keys=False, allow_unicode=True, width=120)
    lines = ["# Items that need a human look after import", "",
             f"{len(conferences)} conferences and {len(awards)} awards imported. "
             f"{len(review)} items flagged below. Nothing was guessed: the original text is kept in each item's raw_* fields.", ""]
    for name, tab, flags in review:
        lines.append(f"- **{name}** ({tab}): " + "; ".join(flags))
    (DATA / "REVIEW.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"conferences={len(conferences)} awards={len(awards)} flagged={len(review)}")


if __name__ == "__main__":
    main(sys.argv[1])
