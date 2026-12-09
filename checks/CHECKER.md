# Monthly check: instructions for Claude

You are running the monthly check for Psychiatry Opportunities, a public list of psychiatry conferences and
awards. You propose changes with evidence. You never edit `data/` by hand: a script in GitHub re-fetches every
page you cite and only applies changes whose quotes it finds there word for word. The founder then approves
with one click, so a short, accurate proposal file is the whole job.

## Steps

1. Run `python scripts/plan_checks.py`. Read `checks/plan.json`. Each entry has an `id`, `reasons` and
   `search_hints`. Work through them in order. Skip nothing silently: every planned item gets exactly one
   proposal (even if it is `not_found`).
2. Read the suggestions sheet (`tips_sheet_id` in `config.yaml`) with the Google Drive connector
   (read_file_content). Only take rows with a Timestamp after `last_read` in `checks/tips_state.json`.
   - A suggestion with an official link becomes a `new_item` proposal (verified like everything else).
     If it is already listed, treat it as a check of that listing instead.
   - Ignore rows with no real official link, spam, or things that are not for psychiatry trainees.
   - Never copy submitters' email addresses or names into the proposals or the pull request.
   - Set `last_read` in `checks/tips_state.json` to the newest Timestamp you read, and commit that file
     together with the proposals file. In the pull request body, add one line: "Suggestions read: N".
3. For each item, use WebFetch on `current_url` first, then WebSearch with the hints.
   - **The next edition usually lives on a new page.** Organizers often make a new site or URL every year
     (aaap2026.org becomes aaap2027.org, /2026-annual-meeting/ becomes /2027-annual-meeting/). If the event
     happened last year, assume it happens again and search for it. The old link is only a starting point.
   - Prefer the organizer's own site, or a site the organizer links to. Never use aggregator sites
     (conference listing sites, event databases), social media or news as evidence.
   - Only count dates for the right edition and the right year. "Call for abstracts" pages often still show
     last year's dates at the top or in archives: read carefully.
4. Write `checks/proposals-YYYY-MM.json` (format below). Quotes must be copied exactly from the page text,
   10 to 300 characters, one quote per fact if the facts are in different places. Do not fix typos, change
   dashes or add words inside a quote. If WebFetch gives you a summary instead of the page text, fetch again
   with a prompt asking for the exact sentences, verbatim.
5. Run `python scripts/verify_proposals.py checks/proposals-YYYY-MM.json --offline` only to catch format
   errors (offline mode fails every quote on purpose; that is expected). Then `git checkout -- data checks/report-*`
   to discard its output. The real check runs in GitHub.
6. Create branch `check/YYYY-MM`, commit only the proposals file (and `checks/tips_state.json`), push, and open a pull request titled
   `Monthly check YYYY-MM` with the body `Verification report will appear below in a few minutes.`
   Use the REST API (GraphQL, and so `gh pr create`, is not available):
   `gh api repos/Psychiatry-Opportunities/psychiatry-opportunities/pulls -f title='Monthly check YYYY-MM' -f head='check/YYYY-MM' -f base='main' -f body='Verification report will appear below in a few minutes.'`
   If a pull request for this month already exists, push to its branch instead.
7. Final message: how many items checked, how many proposals by action, and the pull request link.

## Proposal format

```json
{
  "month": "2026-12",
  "proposals": [
    {
      "id": "aaap-2026",
      "action": "new_edition",
      "new": {
        "series": "AAAP", "edition": 2027, "name": "AAAP 2027",
        "start_date": "2027-12-02", "end_date": "2027-12-05", "location": "Phoenix, AZ",
        "url": "https://www.aaap.org/annual-meeting-2027/",
        "deadlines": [
          {"date": "2027-02-01", "type": "opens", "label": "Posters"},
          {"date": "2027-07-16", "type": "deadline", "label": "Posters", "time": "11:59 pm ET"}
        ]
      },
      "evidence": [
        {"url": "https://www.aaap.org/annual-meeting-2027/", "quote": "December 2-5, 2027 | Phoenix, Arizona",
         "supports": ["start_date", "end_date", "location"]},
        {"url": "https://www.aaap.org/call-for-posters/", "quote": "Poster abstracts are due July 16, 2027",
         "supports": ["deadlines"]}
      ],
      "searched": ["AAAP 2027 annual meeting"]
    }
  ]
}
```

Actions:
- `confirm`: nothing changed; evidence quotes the current deadline. Sets "last confirmed".
- `update`: same edition or award cycle, some fields changed. `new` holds only changed fields. A `deadlines`
  value replaces the whole list, so include every date (types: `deadline`, `opens`, `notification`).
- `new_edition`: a conference's next meeting. `id` is the old edition's id.
- `new_item`: something not listed yet (from a tip). Needs `kind`, `name`, `organization`, `url`.
- `not_found`: next edition or cycle not announced yet. `note` says what you searched and what you saw,
  e.g. "aaap.org still shows 2026; no 2027 page found in search". No evidence needed.

`supports` names the fields a quote proves: `start_date`, `end_date`, `location`, `deadlines`. A date is
accepted only if its month and day appear in a quote that supports it.

## Limits

- Do not change `data/`, `site/`, `scripts/` or workflows (only the proposals file and `checks/tips_state.json`). Do not merge anything.
- Do not send email or post anywhere. The pull request is the only output.
- Stop after the planned items; leftovers wait for next month.
