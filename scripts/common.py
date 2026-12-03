"""Shared helpers: load config/data and work out an item's status from its dates.

Status is always computed from dates, never stored, so it can't go stale.
"""
import datetime as dt
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def load_config():
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def load_items():
    items = []
    for fname in ("conferences.yaml", "awards.yaml"):
        items += yaml.safe_load((DATA / fname).read_text(encoding="utf-8")) or []
    return items


def save_items(items):
    header = "# Edited through pull requests. Original sheet values kept in raw_* fields.\n"
    for fname, kind in (("conferences.yaml", "conference"), ("awards.yaml", "award")):
        subset = [i for i in items if i["kind"] == kind]
        with open(DATA / fname, "w", encoding="utf-8") as f:
            f.write(header)
            yaml.safe_dump(subset, f, sort_keys=False, allow_unicode=True, width=120)


def d(s):
    return dt.date.fromisoformat(s) if s else None


def current_items(items):
    """Items shown on the site: superseded editions and duplicates are hidden."""
    return [i for i in items if not i.get("superseded") and not i.get("hidden")]


def status(item, today=None):
    """Return (code, text). code is one of: open, opens_soon, closed, upcoming_unknown, past, no_deadline."""
    today = today or dt.date.today()
    dls = [x for x in item.get("deadlines", []) if x.get("type") == "deadline" and not x.get("note")]
    opens = [d(x["date"]) for x in item.get("deadlines", []) if x.get("type") == "opens"]
    future = sorted((d(x["date"]), x) for x in dls if d(x["date"]) >= today)
    end = d(item.get("end_date"))
    if item["kind"] == "conference" and end and end < today:
        return "past", "Event over. Next edition not announced yet"
    if future:
        nxt, x = future[0]
        upcoming_open = [o for o in opens if o > today and o <= nxt]
        if upcoming_open:
            return "opens_soon", f"Opens {fmt(min(upcoming_open))}"
        label = f" ({x['label']})" if x.get("label") else ""
        return "open", f"Deadline {fmt(nxt)}{label}"
    if item.get("no_abstracts"):
        return "no_deadline", "No abstract submissions (CME course)"
    if item.get("deadline_recurring"):
        m, day = map(int, item["deadline_recurring"].split("-"))
        guess = dt.date(today.year, m, day)
        if guess < today:
            guess = dt.date(today.year + 1, m, day)
        return "open", f"Usually due {fmt(guess)} (not yet confirmed)"
    if item.get("deadline_estimate"):
        return "upcoming_unknown", f"Deadline expected around {item['deadline_estimate']}"
    if dls:
        return "closed", "Closed for this cycle"
    return "upcoming_unknown", "Deadline not announced yet"


def next_deadline(item, today=None):
    today = today or dt.date.today()
    dates = sorted(d(x["date"]) for x in item.get("deadlines", [])
                   if x.get("type") == "deadline" and not x.get("note") and d(x["date"]) >= today)
    return dates[0] if dates else None


def fmt(date):
    return f"{date:%b} {date.day}, {date.year}"
