"""Decide which listings the monthly check should look at, and why. Writes checks/plan.json.

Rule of thumb from the founder: if an event happened one year, it almost surely happens the next year,
often on a NEW web page (e.g. aaap2026.org -> aaap2027.org). So a finished edition always triggers a
web search for the next one; the old link is only a starting point.

Usage: python scripts/plan_checks.py [--max 45] [--today YYYY-MM-DD]
"""
import argparse
import datetime as dt
import json

from common import ROOT, current_items, d, load_items, next_deadline

PRIORITY = {"confirm_soon_deadline": 0, "find_next_edition": 1, "find_deadline": 2, "find_next_cycle": 3,
            "first_verification": 4, "reverify": 5}


def reasons_for(item, today):
    out = []
    nd = next_deadline(item, today)
    end = d(item.get("end_date"))
    last = d(item.get("last_verified"))
    searched = d((item.get("next_search") or {}).get("last_searched"))
    recently_searched = searched and (today - searched).days < 25
    if item["kind"] == "conference":
        if end and end < today and not recently_searched:
            out.append("find_next_edition")
        elif not nd and not item.get("no_abstracts") and not recently_searched:
            out.append("find_deadline")
    else:
        if not nd and not recently_searched:
            out.append("find_next_cycle")
    if nd and (nd - today).days <= 75 and (not last or (today - last).days > 20):
        out.append("confirm_soon_deadline")
    if not out:
        if not last:
            out.append("first_verification")
        elif (today - last).days > 180:
            out.append("reverify")
    return out


def search_hints(item, today):
    year = today.year if today.month < 7 else today.year + 1
    name = item.get("series") or item["name"]
    org = item.get("organization") or ""
    if item["kind"] == "conference":
        nxt = (item.get("edition") or year - 1) + 1
        return [f"{name} {nxt} annual meeting dates abstract deadline",
                f"{org} {nxt} annual meeting call for abstracts".strip()]
    return [f"{item['name']} {year} application deadline", f"{org} {item['name']} deadline".strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=45)
    ap.add_argument("--today")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    checks = []
    for it in current_items(load_items()):
        rs = reasons_for(it, today)
        if rs:
            checks.append({"id": it["id"], "kind": it["kind"], "name": it["name"], "organization": it.get("organization"),
                           "edition": it.get("edition"), "current_url": it.get("url"), "reasons": rs,
                           "search_hints": search_hints(it, today) if rs[0].startswith("find") else []})
    checks.sort(key=lambda c: min(PRIORITY[r] for r in c["reasons"]))
    plan = {"month": f"{today:%Y-%m}", "today": today.isoformat(), "total_needing_check": len(checks),
            "checks": checks[:a.max], "deferred_to_next_month": [c["id"] for c in checks[a.max:]]}
    (ROOT / "checks").mkdir(exist_ok=True)
    (ROOT / "checks" / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
    counts = {}
    for c in checks:
        counts[c["reasons"][0]] = counts.get(c["reasons"][0], 0) + 1
    print(f"{len(checks)} items need a check ({counts}); {len(plan['checks'])} planned this month")


if __name__ == "__main__":
    main()
