"""LinkedIn's public job search and its page for one job, both as any visitor who is not signed in.

The search finds the jobs at companies no board reads and no list gives; the job page gives a job's text,
for those and for the Tech Map's jobs, by the job's number. No account and no sign-in; within a run the cookies
LinkedIn gives any guest are sent back, as a browser does. A refusal is waited out twice, and the third one stops
LinkedIn for the day (see scout.complete, which paces the requests and keeps the count low).
"""

from __future__ import annotations

import http.cookiejar
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

import fetch_jobs
import workday

JOB = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{number}"
SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?"
# The roles searched for each day, in Israel, at internship, entry, associate and mid-senior level, since
# recruiters often leave mid-senior on a posting that asks for one or two years. Only the past two days are
# asked for, because the search ranks by relevance and a week's first pages repeat the same older jobs daily,
# while two days still cover a run that was missed.
QUERIES = ["Backend Developer", "Full Stack Developer", "Software Engineer", "DevOps Engineer",
           "Junior Developer", "Junior Software Engineer", "AI Engineer", "Graduate Software Engineer"]
SEARCH_FILTERS = {"location": "Israel", "geoId": "101620260", "f_TPR": "r172800", "f_E": "1,2,3,4"}
PAGE_SIZE = 10
CARD = re.compile(r"<li>(.*?)</li>", re.S)
CARD_FIELDS = {"title": re.compile(r'base-search-card__title[^>]*>(.*?)</h3>', re.S),
               "company": re.compile(r'base-search-card__subtitle[^>]*>(.*?)</h4>', re.S),
               "location": re.compile(r'job-search-card__location[^>]*>(.*?)</span>', re.S),
               "url": re.compile(r'base-card__full-link[^>]*href="([^"?]*)'),
               "posted": re.compile(r'<time[^>]*datetime="([^"]*)"')}
NUMBER = re.compile(r"linkedin\.com/jobs/view/\S*?-?(\d{8,})(?:\D|$)")
# The client says what it is, since a browser name over a connection that is not a browser's looks like a disguise.
AGENT = "job-agent/1.0 (personal job search; reads public job postings, a few a day)"
DESCRIPTION = re.compile(r'show-more-less-html__markup[^>]*>(.*?)</div>', re.S)
POSTED = re.compile(r'posted-time-ago__text[^>]*>(.*?)</span>', re.S)
CRITERIA = re.compile(r'description__job-criteria-subheader[^>]*>(.*?)</h3>\s*<span[^>]*description__job-criteria-text[^>]*>(.*?)</span>', re.S)
CLOSED = re.compile(r"(No longer|Not currently) accepting applications", re.I)
AGO = re.compile(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", re.I)
DAYS = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


class Refused(Exception):
    """LinkedIn answered with a block, a rate limit or a sign-in page: stop asking for now."""


# LinkedIn's refusals last minutes, so a run waits them out twice before it gives up for the day.
REFUSAL_WAITS = (15 * 60, 30 * 60)
REFUSAL_CODES = (429, 999)
# A refusal waited out makes the next requests three times further apart, until CALM_AFTER pass in a row.
slowdown = 1.0
CALM_AFTER = 5
passed_in_a_row = 0
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
                                     urllib.request.HTTPSHandler(context=workday.CONTEXT))


def refusal_details(code: int, headers) -> str:
    """The parts of a refusal that say who refused and for how long, kept with the reason on the sources page."""
    parts = [f"HTTP {code}"]
    for name in ("Retry-After", "Server", "cf-mitigated", "CF-RAY"):
        if headers and headers.get(name):
            parts.append(f"{name} {headers.get(name)}")
    return ", ".join(parts)


def number_of(url: str) -> str:
    found = NUMBER.search(url or "")
    return found.group(1) if found else ""


def posted_on(text: str, today: date | None = None) -> str:
    """The date a page's "3 days ago" stands for."""
    found = AGO.search(text or "")
    if not found:
        return ""
    return ((today or date.today()) - timedelta(days=int(found.group(1)) * DAYS[found.group(2).lower()])).isoformat()


def parse(page: str, today: date | None = None) -> dict:
    """Read a job page into its text, posting date and state. "closed" when it takes no more applicants,
    "unparsed" when its text cannot be found, which is how a change in the page shows."""
    if CLOSED.search(page):
        return {"result": "closed"}
    body = DESCRIPTION.search(page)
    text = fetch_jobs.strip_html(body.group(1)) if body else ""
    if len(text) < 200:
        return {"result": "unparsed"}
    criteria = " ".join(f"{fetch_jobs.strip_html(k)}: {fetch_jobs.strip_html(v)}." for k, v in CRITERIA.findall(page))
    posted = POSTED.search(page)
    return {"result": "text", "text": (text + (" " + criteria if criteria else "")).strip(),
            "posted": posted_on(fetch_jobs.strip_html(posted.group(1)), today) if posted else ""}


def parse_cards(page: str) -> list[dict]:
    """Read a page of search results into each job's title, company, place, link and posting date."""
    cards = []
    for block in CARD.findall(page):
        card = {field: (found.group(1).strip() if (found := pattern.search(block)) else "")
                for field, pattern in CARD_FIELDS.items()}
        for field in ("title", "company", "location"):
            card[field] = " ".join(fetch_jobs.strip_html(card[field]).split())
        if card["url"] and card["title"] and number_of(card["url"]):
            cards.append(card)
    return cards


def ask(url: str) -> str:
    """One page as a visitor who is not signed in, waiting out a refusal twice. Raises Refused on the third.

    Any other HTTP error, such as 404 for a job that was taken down, is left to the caller.
    """
    global slowdown, passed_in_a_row
    for wait in (*REFUSAL_WAITS, None):
        request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html"})
        try:
            with OPENER.open(request, timeout=25) as response:
                final, page = response.geturl(), response.read().decode("utf-8", "replace")
            if not re.search(r"authwall|/login|/uas/", final):
                passed_in_a_row += 1
                if passed_in_a_row >= CALM_AFTER:
                    slowdown = 1.0
                return page
            why, asked_for = "sign-in page", 0
        except urllib.error.HTTPError as error:
            if error.code not in REFUSAL_CODES:
                raise
            why = refusal_details(error.code, error.headers)
            retry_after = (error.headers.get("Retry-After") or "") if error.headers else ""
            asked_for = int(retry_after) if retry_after.isdigit() else 0
        if wait is None or asked_for > 3600:
            raise Refused(why)
        slowdown, passed_in_a_row = 3.0, 0
        print(f"  {time.strftime('%H:%M')} LinkedIn refused ({why}), waiting {max(wait, asked_for) // 60} minutes",
              flush=True)
        time.sleep(max(wait, asked_for))
    raise Refused("unreachable")


def alert_jobs(text: str) -> list[dict]:
    """The jobs a job alert mail lists, each as its title, company, place and link, like a search card."""
    jobs = []
    # The mails come with Windows line ends, so the dashed line between jobs is found whatever ends it.
    for block in re.split(r"\r?\n[ \t]*-{20,}[ \t]*\r?\n", text):
        link = re.search(r"View job: https://www\.linkedin\.com/\S*?jobs/view/(\d{8,})", block)
        # A block may open with the mail's own lines, such as the alert's search or a saved job's button and link,
        # which name no job.
        lines = [line.strip() for line in block.splitlines() if line.strip() and not line.strip().startswith(
            ("Your job alert for", "Jobs similar to", "Your saved job", "Your other saved jobs", "Apply now", "http"))]
        if link and len(lines) >= 4:
            jobs.append({"title": lines[0], "company": lines[1], "location": lines[2],
                         "url": f"https://il.linkedin.com/jobs/view/{link.group(1)}", "posted": ""})
    return jobs


def search(keywords: str, start: int = 0, seconds: int | None = None) -> list[dict]:
    """One page of the public job search, PAGE_SIZE jobs from start, posted in the last seconds if given."""
    filters = {**SEARCH_FILTERS, **({"f_TPR": f"r{seconds}"} if seconds else {})}
    try:
        page = ask(SEARCH + urllib.parse.urlencode({"keywords": keywords, **filters, "start": start}))
    except urllib.error.HTTPError as error:
        raise Refused(f"{refusal_details(error.code, error.headers)} on the search")
    return parse_cards(page)


def read(number: str) -> dict:
    """Ask for one job page. Raises Refused on any answer that means "stop"."""
    try:
        page = ask(JOB.format(number=number))
    except urllib.error.HTTPError as error:
        if error.code in (404, 410):
            return {"result": "gone"}
        raise Refused(refusal_details(error.code, error.headers))
    return parse(page)
