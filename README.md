# Psychiatry Opportunities

A free, public list of conferences, awards and fellowships for psychiatry residents. Deadlines are checked
every month against each organizer's own website, and a monthly email goes out with what is due soon.

- **Site:** see the link in this repository's About box
- **Calendar:** subscribe to `calendar.ics` on the site to get every deadline in Google Calendar or Outlook
- **Data:** [`data/conferences.yaml`](data/conferences.yaml) and [`data/awards.yaml`](data/awards.yaml)

## How it stays up to date

1. **On the 1st of each month**, Claude reads [`checks/CHECKER.md`](checks/CHECKER.md), works through the
   listings that need attention ([`scripts/plan_checks.py`](scripts/plan_checks.py) decides which), and
   searches the web for anything new. Conferences often move to a new web page each year, so when a meeting
   is over, the check searches for the next edition instead of trusting last year's link.
2. Claude opens a pull request with proposed changes. Each change carries a word-for-word quote and the page
   it came from.
3. **A GitHub Action re-opens every cited page** ([`scripts/verify_proposals.py`](scripts/verify_proposals.py)).
   A change is applied only if the quote is really on the page and the new dates appear in it. Everything
   else is listed as "couldn't confirm" and left out.
4. **A person approves** by merging the pull request. The site rebuilds itself.
5. **On the 3rd**, the newsletter is drafted from the data and scheduled for the 5th. A preview issue is
   opened; closing it cancels the email.

Open/closed status is never stored: the site works it out from the dates, so nothing goes stale between checks.

## Running it locally

```
pip install -r requirements.txt
python scripts/build_site.py        # builds dist/
python scripts/plan_checks.py       # what this month's check would look at
python scripts/newsletter.py build  # this month's email, as HTML
```

## Corrections

Spotted a wrong date? Use "Suggest an opportunity" on the site, or open an issue with a link to the official page.
