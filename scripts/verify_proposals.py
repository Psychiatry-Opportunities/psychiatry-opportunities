"""Check every proposed change against its source page, apply the ones that hold up, write a report.

A change is applied only if (1) the quoted sentence is really on the source page, fetched fresh here, and
(2) each new date/location appears in a quote that is marked as supporting it. Anything else is left out
of the data and listed in the report as "couldn't confirm", so nothing unverified reaches the site.

Usage: python scripts/verify_proposals.py checks/proposals-2026-12.json [--today YYYY-MM-DD] [--offline]
Writes: data/*.yaml (updated), checks/report-<month>.md
"""
import argparse
import copy
import datetime as dt
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from common import ROOT, d, fmt, load_items, save_items

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36 psychiatry-opportunities-checker")
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
DATE_FIELDS = ("start_date", "end_date")
_cache = {}


def norm(s):
    s = unicodedata.normalize("NFKC", s or "")
    s = s.replace("–", "-").replace("—", "-").replace("−", "-")
    s = s.replace("‘", "'").replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip().lower()


def page_text(url, offline=False):
    if url in _cache:
        return _cache[url]
    if offline:
        _cache[url] = (None, "offline mode")
        return _cache[url]
    try:
        r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en"}, timeout=30, allow_redirects=True)
        if r.status_code >= 400:
            _cache[url] = (None, f"page returned HTTP {r.status_code}")
            return _cache[url]
        ctype = r.headers.get("content-type", "")
        if "pdf" in ctype or url.lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader
                text = " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
            except Exception as e:  # noqa: BLE001
                _cache[url] = (None, f"could not read PDF ({e.__class__.__name__})")
                return _cache[url]
        else:
            soup = BeautifulSoup(r.text, "html.parser")
            for t in soup(["script", "style", "noscript"]):
                t.decompose()
            metas = " ".join(m.get("content", "") for m in soup.find_all("meta") if m.get("content"))
            text = soup.get_text(" ") + " " + metas
        _cache[url] = (norm(text), None)
    except requests.RequestException as e:
        _cache[url] = (None, f"could not open page ({e.__class__.__name__})")
    return _cache[url]


def date_in(quote_n, iso):
    """True if the quote mentions this date's month and day (any common format)."""
    day = d(iso)
    mname = MONTHS[day.month - 1]
    months = {mname, mname[:3], "sept"} if day.month == 9 else {mname, mname[:3]}
    has_month = any(re.search(rf"\b{m}\b\.?", quote_n) for m in months)
    has_day = re.search(rf"(?<![\d]){day.day}(?![\d])", quote_n)
    numeric = any(f in quote_n for f in (
        f"{day.month}/{day.day}/{day.year}", f"{day.month:02d}/{day.day:02d}/{day.year}",
        f"{day.day}/{day.month}/{day.year}", f"{day.day:02d}/{day.month:02d}/{day.year}", day.isoformat(),
        f"{day.day}.{day.month}.{day.year}", f"{day.day:02d}.{day.month:02d}.{day.year}"))
    return bool((has_month and has_day) or numeric)


def check_proposal(p, offline):
    """Return (verified_evidence, problems)."""
    good, problems = [], []
    for ev in p.get("evidence", []):
        text, err = page_text(ev["url"], offline)
        q = norm(ev.get("quote", ""))
        if err:
            problems.append(f"{err}: {ev['url']}")
        elif len(q) < 12:
            problems.append("quote too short to check")
        elif q not in text:
            problems.append(f"quote not found on {ev['url']}")
        else:
            good.append({**ev, "_q": q})
    new = p.get("new", {})
    supported = lambda field: [e for e in good if field in e.get("supports", [])]
    for f in DATE_FIELDS:
        if new.get(f) and not any(date_in(e["_q"], new[f]) for e in supported(f)):
            problems.append(f"{f} {new[f]} is not in any confirmed quote")
            new.pop(f, None)
    if new.get("location"):
        city = norm(new["location"].split(",")[0])
        if not any(city in e["_q"] for e in supported("location")):
            problems.append(f"location '{new['location']}' is not in any confirmed quote")
            new.pop("location")
    if "deadlines" in new:
        kept = []
        for x in new["deadlines"]:
            if any(date_in(e["_q"], x["date"]) for e in supported("deadlines")):
                kept.append(x)
            else:
                problems.append(f"deadline {x['date']} is not in any confirmed quote")
        new["deadlines"] = kept
        if not kept:
            new.pop("deadlines")
    if new.get("url") and not (any(e["url"] == new["url"] for e in good) or page_text(new["url"], offline)[0]):
        problems.append(f"new link {new['url']} did not open")
        new.pop("url")
    return good, problems


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def summarize_change(old, new):
    """Readable 'old -> new' lines, only for fields that actually changed."""
    old = old or {}

    def dl_text(lst):
        return ", ".join(f"{fmt(d(x['date']))}{' (' + x['label'] + ')' if x.get('label') else ''}"
                         for x in lst or [] if x.get("type", "deadline") == "deadline")

    parts = []
    for k, v in new.items():
        if k == "deadlines":
            ov, nv = dl_text(old.get("deadlines")), dl_text(v)
            if nv and ov != nv:
                parts.append(f"deadline: {ov or 'none'} → **{nv}**")
        elif k in ("start_date", "end_date", "location", "url", "name") and old.get(k) != v:
            parts.append(f"{k.replace('_', ' ')}: {old.get(k) or 'none'} → **{v}**")
    return "<br>".join(parts) or "re-confirmed, no change"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proposals")
    ap.add_argument("--today")
    ap.add_argument("--offline", action="store_true", help="skip fetching (for tests): every quote fails")
    a = ap.parse_args()
    today = a.today or dt.date.today().isoformat()
    doc = json.loads(Path(a.proposals).read_text(encoding="utf-8"))
    items = load_items()
    by_id = {i["id"]: i for i in items}
    ready, failed, not_found = [], [], []

    for p in doc["proposals"]:
        old = by_id.get(p.get("id"))
        before = copy.deepcopy(old) if old else None
        action = p["action"]
        if action == "not_found":
            if old:
                old["next_search"] = {"last_searched": today, "result": p.get("note", "not announced yet")}
            not_found.append((p, old))
            continue
        good, problems = check_proposal(p, a.offline)
        new = p.get("new", {})
        if not good:
            failed.append((p, old, list(dict.fromkeys(problems))))
            continue
        src = good[0]["url"]
        if action == "confirm":
            if old:
                old["last_verified"], old["verified_by"] = today, "quote-check"
            ready.append((p, before, {}, src, problems))
        elif action == "update" and old:
            for k, v in new.items():
                old[k] = v
            old["last_verified"], old["verified_by"] = today, "quote-check"
            if "deadlines" in new:
                old.pop("deadline_estimate", None)
            ready.append((p, before, new, src, problems))
        elif action in ("new_edition", "new_item") and (new.get("start_date") or new.get("deadlines")):
            base = {k: v for k, v in (old or {}).items() if k in ("kind", "series", "organization", "focus")}
            edition = new.get("edition") or (d(new["start_date"]).year if new.get("start_date") else None)
            item = {**base, "kind": new.get("kind", base.get("kind", "conference")), **new, "edition": edition}
            item.setdefault("name", f"{item.get('series', '')} {edition}".strip())
            new_id = slug(f"{item.get('series') or item['name']}-{edition}") if edition else slug(item["name"])
            item = {"id": new_id, **{k: v for k, v in item.items() if k != "id"}}
            item.setdefault("deadlines", [])
            item["last_verified"], item["verified_by"], item["added"] = today, "quote-check", today
            if item["id"] in by_id:
                failed.append((p, old, problems + [f"{item['id']} already exists"]))
                continue
            items.append(item)
            by_id[item["id"]] = item
            if old and action == "new_edition":
                old["superseded"] = True
            ready.append((p, before, new, src, problems))
        else:
            failed.append((p, old, problems + ["nothing left to apply after checks"]))

    save_items(items)
    month = doc.get("month", today[:7])
    lines = [f"## Monthly check, {month}", "",
             f"**{len(ready)} ready** (merging this request publishes them) · {len(failed)} couldn't be confirmed (not applied) · "
             f"{len(not_found)} not announced yet", ""]
    if ready:
        lines += ["### Ready to approve", "", "| Listing | Change | Source |", "|---|---|---|"]
        for p, old, new, src, probs in ready:
            if p["action"] == "new_edition":
                name = f"{new.get('series') or (old or {}).get('series', '')} {new.get('edition') or ''}".strip()
                label = f"🆕 next edition (replaces {(old or {}).get('name', '')})"
            else:
                name = (old or {}).get("name") or new.get("name") or p.get("id")
                label = "🆕 new listing" if p["action"] == "new_item" else ""

            note = f"<br>⚠️ dropped: {'; '.join(probs)}" if probs else ""
            lines.append(f"| {name} {label} | {summarize_change(old if p['action'] == 'update' else {}, new)}{note} | [link]({src}) |")
        lines.append("")
    if failed:
        lines += ["<details><summary>Couldn't confirm automatically, not applied (" + str(len(failed)) + ")</summary>", "",
                  "| Listing | Why | Where to look |", "|---|---|---|"]
        for p, old, probs in failed:
            name = (old or {}).get("name") or p.get("new", {}).get("name") or p.get("id")
            url = (p.get("evidence") or [{}])[0].get("url", "")
            lines.append(f"| {name} | {'; '.join(probs)} | {f'[link]({url})' if url else ''} |")
        lines += ["", "</details>", ""]
    if not_found:
        lines += ["<details><summary>Next date not announced yet (" + str(len(not_found)) + ")</summary>", ""]
        for p, old in not_found:
            lines.append(f"- {(old or {}).get('name', p.get('id'))}: {p.get('note', '')}")
        lines += ["", "</details>", ""]
    lines.append("_Every applied change was matched word-for-word against the page linked. "
                 "To skip a change, comment on it or edit `data/` before merging._")
    out = ROOT / "checks" / f"report-{month}.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"ready={len(ready)} failed={len(failed)} not_found={len(not_found)} -> {out}")


if __name__ == "__main__":
    sys.exit(main())
