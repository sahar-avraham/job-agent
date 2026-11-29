"""Checks of the code that reads other sites, on short pages written to their shape, with no network.

A site that changes its pages breaks these readers quietly, so each reader is held to the shape it
was written for. Run from the project folder: python -m unittest discover tests
"""

import io
import json
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import devjobs  # noqa: E402
import fetch_jobs  # noqa: E402
import filter_jobs  # noqa: E402
import linkedin  # noqa: E402
import run  # noqa: E402
import scout  # noqa: E402
import score_job  # noqa: E402
import store  # noqa: E402

TEXT = "Build backend services in Python and Java, own them in production, and work with the product team. " * 4

JOB_PAGE = f"""
<span class="posted-time-ago__text topcard__flavor--metadata">
  3 days ago
</span>
<div class="show-more-less-html__markup relative overflow-hidden">
  <p>{TEXT}</p><ul><li>2 years of experience</li></ul>
</div>
<ul class="description__job-criteria-list">
  <li><h3 class="description__job-criteria-subheader">Seniority level</h3>
      <span class="description__job-criteria-text description__job-criteria-text--criteria">Entry level</span></li>
  <li><h3 class="description__job-criteria-subheader">Employment type</h3>
      <span class="description__job-criteria-text description__job-criteria-text--criteria">Full-time</span></li>
</ul>
"""

SEARCH_PAGE = """
<li><div class="base-card base-search-card job-search-card">
  <a class="base-card__full-link absolute" href="https://il.linkedin.com/jobs/view/backend-developer-at-example-4400000021?position=1&amp;pageNum=0">
  </a>
  <h3 class="base-search-card__title">Backend Developer &amp; Data</h3>
  <h4 class="base-search-card__subtitle"><a href="x">Example Ltd</a></h4>
  <span class="job-search-card__location">Tel Aviv-Yafo, Tel Aviv District, Israel</span>
  <time class="job-search-card__listdate" datetime="2026-10-31">1 day ago</time>
</div></li>
<li><div class="base-card"><h3 class="base-search-card__title">No link</h3></div></li>
"""

CARD = """
<a class="name-job" target="_blank" href="https://www.devjobs.co.il/job-details/4400000001" wire:click="x">Backend Developer &amp; Data
</a>
<div class="w-100"><span class="location-small">Tel Aviv (Hybrid)</span><span class="card-time">Oct 07, 2026</span></div>
"""


class LinkedInPage(unittest.TestCase):
    def test_number_comes_from_the_end_of_the_link(self):
        self.assertEqual(linkedin.number_of(
            "https://il.linkedin.com/jobs/view/backend-developer-at-example-4400000022?utm_source=x"), "4400000022")
        self.assertEqual(linkedin.number_of("https://example.com/jobs/1"), "")

    def test_relative_dates(self):
        today = date(2026, 10, 9)
        self.assertEqual(linkedin.posted_on("3 days ago", today), "2026-10-06")
        self.assertEqual(linkedin.posted_on("2 weeks ago", today), "2026-09-25")
        self.assertEqual(linkedin.posted_on("5 hours ago", today), "2026-10-09")
        self.assertEqual(linkedin.posted_on("recently", today), "")

    def test_a_page_gives_its_text_criteria_and_date(self):
        found = linkedin.parse(JOB_PAGE, date(2026, 10, 9))
        self.assertEqual(found["result"], "text")
        self.assertEqual(found["posted"], "2026-10-06")
        self.assertIn("2 years of experience", found["text"])
        self.assertIn("Seniority level: Entry level.", found["text"])

    def test_a_closed_job_is_closed(self):
        self.assertEqual(linkedin.parse(JOB_PAGE + "<figcaption>No longer accepting applications</figcaption>")["result"],
                         "closed")

    def test_a_page_without_its_text_is_unparsed(self):
        self.assertEqual(linkedin.parse("<html><body>Sign in to see this job</body></html>")["result"], "unparsed")


class LinkedInSearch(unittest.TestCase):
    def test_a_result_gives_title_company_place_link_and_date(self):
        self.assertEqual(linkedin.parse_cards(SEARCH_PAGE), [{
            "title": "Backend Developer & Data", "company": "Example Ltd",
            "location": "Tel Aviv-Yafo, Tel Aviv District, Israel",
            "url": "https://il.linkedin.com/jobs/view/backend-developer-at-example-4400000021", "posted": "2026-10-31"}])

    def test_a_rule_counts_once_whatever_tripped_it(self):
        self.assertEqual(run.short_reason("too senior (senior)"), "too senior")
        self.assertEqual(run.short_reason("wants 5+ years"), "wants more years")


ALERT_MAIL = """Your job alert for software engineer in Israel
Junior Full-Stack Developer
Example Ltd
Petah Tikva
Apply with resume & profile
View job: https://www.linkedin.com/comm/jobs/view/4400000023/?trackingId=x

---------------------------------------------------------

Python Developer
Other Co
Ramat Gan

This company is actively hiring
View job: https://www.linkedin.com/comm/jobs/view/4400000024/?trackingId=y

---------------------------------------------------------

See all jobs on LinkedIn:  https://www.linkedin.com/comm/jobs/search-results/?x
"""


class LinkedInAlerts(unittest.TestCase):
    def test_an_alert_mail_gives_each_job_as_a_search_card(self):
        self.assertEqual(linkedin.alert_jobs(ALERT_MAIL), [
            {"title": "Junior Full-Stack Developer", "company": "Example Ltd", "location": "Petah Tikva",
             "url": "https://il.linkedin.com/jobs/view/4400000023", "posted": ""},
            {"title": "Python Developer", "company": "Other Co", "location": "Ramat Gan",
             "url": "https://il.linkedin.com/jobs/view/4400000024", "posted": ""}])

    def test_a_saved_job_reminder_skips_its_button_and_link(self):
        text = ("Your saved job at Example Ltd is still available.\n\nTest Engineer\nExample Ltd\nTel Aviv-Yafo, Israel\n"
                "View job: https://www.linkedin.com/comm/jobs/view/4400000025?x\n\n" + "-" * 57 + "\n\nApply now\n\n"
                "      https://www.linkedin.com/comm/jobs/view/4400000025?x\n\nYour other saved jobs        \n"
                "Software Engineer\nOther Co\nHerzliya, Israel\nView job: https://www.linkedin.com/comm/jobs/view/4400000026?y\n")
        self.assertEqual([(j["title"], j["company"], j["location"]) for j in linkedin.alert_jobs(text)],
                         [("Test Engineer", "Example Ltd", "Tel Aviv-Yafo, Israel"),
                          ("Software Engineer", "Other Co", "Herzliya, Israel")])

    def test_windows_line_ends_and_spaces_after_the_dashes_read_the_same(self):
        text = ALERT_MAIL.replace("-\n", "-  \n").replace("\n", "\r\n")
        self.assertEqual(linkedin.alert_jobs(text), linkedin.alert_jobs(ALERT_MAIL))
        self.assertEqual(len(linkedin.alert_jobs(text)), 2)

    def test_a_mailbox_error_midway_leaves_the_run_going_and_the_next_look_where_it_was(self):
        connection = store.connect(":memory:")

        class Mailbox:
            literal = b""

            def uid(self, command, *args):
                if command == "SEARCH":
                    return "OK", [b"1"]
                raise OSError("connection reset")

            def logout(self):
                raise OSError("connection reset")

        with mock.patch.object(scout.mail_sync, "open_mailbox", return_value=Mailbox()), redirect_stdout(io.StringIO()):
            got = scout.read_alerts(connection)
        self.assertEqual(got, {"mails": 0, "listed": 0, "first_listed": 0})
        self.assertFalse(store.get_meta(connection, "linkedin_alerts_read"))

    def test_a_job_the_search_listed_keeps_its_row(self):
        from email import policy
        from email.message import EmailMessage
        connection = store.connect(":memory:")
        listed = "https://il.linkedin.com/jobs/view/python-developer-at-other-co-4400000024"
        store.remember_found(connection, [{"url": listed, "company": "Other Co", "title": "Python Developer",
                                           "location": "Ramat Gan", "posted": ""}])
        mail = EmailMessage()
        mail["Subject"] = "Example Ltd Junior Full-Stack Developer and 1 other job"
        mail.set_content(ALERT_MAIL)

        class Mailbox:
            literal = b""

            def uid(self, command, *args):
                # Sent with Windows line ends, as Gmail gives them.
                return ("OK", [b"1"]) if command == "SEARCH" else ("OK", [(b"1", mail.as_bytes(policy=policy.SMTP))])

            def logout(self):
                pass

        with mock.patch.object(scout.mail_sync, "open_mailbox", return_value=Mailbox()), redirect_stdout(io.StringIO()):
            got = scout.read_alerts(connection)
        self.assertEqual(got, {"mails": 1, "listed": 2, "first_listed": 1})
        urls = sorted(row[0] for row in connection.execute("SELECT url FROM linkedin_found"))
        self.assertEqual(urls, ["https://il.linkedin.com/jobs/view/4400000023", listed])
        alerted = sorted(row[0] for row in connection.execute("SELECT url FROM linkedin_alerted"))
        self.assertEqual(alerted, urls)
        self.assertTrue(store.get_meta(connection, "linkedin_alerts_read"))


class LinkedInVia(unittest.TestCase):
    def test_each_listed_job_says_whether_an_alert_the_search_or_both_listed_it(self):
        connection = store.connect(":memory:")
        urls = {name: f"https://il.linkedin.com/jobs/view/{number}"
                for name, number in (("alert", 4400000011), ("search", 4400000012), ("both", 4400000013))}
        for name, url in urls.items():
            store.remember_found(connection, [{"url": url, "company": "Example", "title": "Developer", "location": "",
                                               "posted": "", "query": "alert" if name == "alert" else "Developer"}])
        connection.executemany("INSERT INTO linkedin_alerted (url, first_seen) VALUES (?, 'now')",
                               [(urls["alert"],), (urls["both"],)])
        self.assertEqual(store.linkedin_via(connection), {url: name for name, url in urls.items()})

    def test_the_linkedin_mail_names_it_too(self):
        job = {"score": 70, "company": "Example", "title": "Developer", "url": "https://il.linkedin.com/jobs/view/1"}
        _, body = run.linkedin_text([{**job, "via": "alert"}, job])
        self.assertIn("70 · Example · Developer · התראת לינקדאין במייל\n", body)
        self.assertIn("70 · Example · Developer\n", body)

    def test_the_card_and_the_filter_follow_it(self):
        import report
        self.assertEqual(report.board_of({"source": "linkedin", "via": "both", "url": "", "company": "X"}), "linkedin-alert")
        self.assertEqual(report.board_of({"source": "linkedin", "via": "search", "url": "", "company": "X"}), "linkedin")


class DevJobsPage(unittest.TestCase):
    def test_a_card_gives_number_title_place_and_date(self):
        self.assertEqual(devjobs.parse_cards(CARD),
                         (("4400000001", "Backend Developer & Data", "Tel Aviv (Hybrid)", "2026-10-07"),))


class Duplicates(unittest.TestCase):
    def test_a_map_job_that_a_board_gave_is_a_duplicate(self):
        mapped = [{"company": "Autofleet", "title": "Senior Full Stack Developer", "url": "m1"},
                  {"company": "Autofleet", "title": "Data Engineer", "url": "m2"}]
        direct = [{"company": "AutoFleet Ltd", "title": "Senior Full Stack Developer", "url": "d1"}]
        self.assertEqual(scout.duplicates(mapped, direct), {"m1"})

    def test_a_job_listed_by_a_fund_under_the_company_name_is_a_duplicate(self):
        mapped = [{"company": "Example Data", "title": "Platform Engineer", "url": "m1"}]
        direct = [{"company": "Example Fund", "title": "Example- Platform Engineer", "url": "d1"},
                  {"company": "Example Fund", "title": "Other Security- Senior Backend Engineer", "url": "d2"}]
        self.assertEqual(scout.duplicates(mapped, direct), {"m1"})

    def test_a_shared_generic_word_is_not_a_duplicate(self):
        mapped = [{"company": "Example Aero Systems", "title": "Software Engineer", "url": "m1"}]
        direct = [{"company": "Other Ltd", "title": "Software Systems Engineer", "url": "d1"}]
        self.assertEqual(scout.duplicates(mapped, direct), set())


class Places(unittest.TestCase):
    def test_a_place_counts_only_as_a_whole_word(self):
        places = fetch_jobs.REGIONS["israel"]
        self.assertTrue(fetch_jobs.names_place("TLV Office", places))
        self.assertTrue(fetch_jobs.names_place("Petach Tikvah · Petach Tikvah", places))
        self.assertFalse(fetch_jobs.names_place("WTLV WJXX-TV Jacksonville", places))
        self.assertFalse(fetch_jobs.names_place("Kanyakumari, Tamilnadu", places))


class Rules(unittest.TestCase):
    def reason(self, title):
        return filter_jobs.rejection_reason({"title": title, "company": "Example", "description": "", "location": "Israel"},
                                            filter_jobs.MAX_YEARS_REQUIRED)

    def test_algorithm_roles_need_software_in_the_title(self):
        self.assertIsNotNone(self.reason("Algorithm Engineer"))
        self.assertIsNone(self.reason("Algorithm Software Engineer"))
        self.assertIsNone(self.reason("Algorithm's Infrastructure Engineer"))

    def test_level_three_passes_when_the_posting_asks_for_few_years(self):
        def reason(title, description):
            return filter_jobs.rejection_reason({"title": title, "company": "Example", "description": description,
                                                 "location": "Israel"}, filter_jobs.MAX_YEARS_REQUIRED)
        self.assertIsNone(reason("Software Engineer III", "2 years of experience in software development"))
        self.assertIsNotNone(reason("Software Engineer III", ""))
        self.assertIsNotNone(reason("Senior Software Engineer III", "2 years of experience in software development"))

    def test_student_and_intern_roles_are_dropped(self):
        self.assertIsNotNone(self.reason("Software Engineer student position"))
        self.assertIsNotNone(self.reason("Backend Intern"))
        self.assertIsNone(self.reason("Graduate Software Engineer"))
        self.assertIsNone(self.reason("Internal Tools Software Engineer"))

    def test_embedded_roles_pass_only_when_junior(self):
        self.assertIsNotNone(self.reason("Embedded Software Engineer"))
        self.assertIsNone(self.reason("Junior Embedded Software Engineer"))

    def test_linkedin_level_label_does_not_waive_years(self):
        reason = AutomationTesting.reason
        text = "Requirements: 4+ years of Go in production. Seniority level: Entry level."
        self.assertEqual(reason("Core database engineer", text), "wants 4+ years")
        self.assertIsNone(reason("Software Engineer", "Requirements: 4+ years of Java. Entry level candidates welcome."))


class AutomationTesting(unittest.TestCase):
    @staticmethod
    def reason(title, description="", title_only=False):
        return filter_jobs.rejection_reason({"title": title, "company": "Example", "description": description,
                                             "location": "Israel"}, filter_jobs.MAX_YEARS_REQUIRED, title_only)

    def test_the_title_decides_when_it_names_the_work(self):
        self.assertIsNone(self.reason("QA Automation Engineer"))
        self.assertIsNone(self.reason("Junior Full Stack Developer (QA Automation)"))
        self.assertIsNotNone(self.reason("Manual QA Tester"))

    def test_a_plain_qa_title_is_read_before_it_is_judged(self):
        self.assertIsNone(self.reason("QA Engineer", title_only=True))
        self.assertIsNone(self.reason("QA Engineer", f"{filter_jobs.LISTING_ONLY}, with no posting text."))
        self.assertIsNotNone(self.reason("Quality Inspector", title_only=True))

    def test_a_plain_qa_title_needs_automation_among_the_requirements(self):
        self.assertIsNone(self.reason("QA Engineer", "Write automated tests for our services."))
        self.assertIsNotNone(self.reason("QA Engineer", "Run test plans by hand.\nAutomation is an advantage."))
        self.assertIsNotNone(self.reason("QA Engineer", "Run test plans.\nNice to have:\nAutomation in Python."))
        self.assertIsNotNone(self.reason("QA Engineer"))

    def test_another_testing_title_also_needs_a_programming_tool(self):
        self.assertIsNotNone(self.reason("Test Engineer", "Build test automation for the lab."))
        self.assertIsNone(self.reason("Test Engineer", "Build test automation.\nStrong Python."))


class NotAJob(unittest.TestCase):
    answer = {"fit": 25, "desirability": 10, "odds": 75, "score": 60, "decision": "review", "reasons": [], "matched": [],
              "gaps": [], "confidence": "high"}

    def test_a_posting_with_no_employment_scores_zero(self):
        verdict = score_job.Verdict.model_validate({**self.answer, "is_job": False})
        self.assertEqual((verdict.score, verdict.decision), (0, "skip"))

    def test_an_answer_without_the_field_keeps_its_score(self):
        self.assertEqual(score_job.Verdict.model_validate(self.answer).score, 60)


class ModelRetry(unittest.TestCase):
    def test_answers_go_on_the_last_run_without_collecting(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            db, profile = str(pathlib.Path(folder) / "t.db"), pathlib.Path(folder) / "profile.md"
            profile.write_text("profile", encoding="utf-8")
            connection = store.connect(db)
            jobs = [{"company": "Example", "title": f"Junior Backend Developer {name}", "location": "Tel Aviv, Israel",
                     "url": f"https://example.com/{name}", "description": TEXT, "posted": ""} for name in ("good", "bad")]
            store.upsert_jobs(connection, jobs)
            number = store.start_run(connection)
            store.finish_run(connection, number, scored=0, failed=2,
                             details=json.dumps({"failed_new": 2, "scored_new": 0, "above": 0}))

            def answer(_, job, __):
                if job["url"].endswith("bad"):
                    raise RuntimeError("still failing")
                verdict = {"score": 70, "decision": "apply"}
                return SimpleNamespace(model_dump=lambda: verdict), None

            with mock.patch.object(run, "collect", side_effect=AssertionError("collected")), \
                    mock.patch.object(run, "score_via_cli", answer), \
                    mock.patch.object(run, "prepare_files"), mock.patch.object(run.report, "write"), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                run.retry_model(db, str(profile))

            row = connection.execute("SELECT scored, failed, details FROM runs WHERE id = ?", (number,)).fetchone()
            connection.close()
        self.assertEqual((row["scored"], row["failed"]), (1, 1))
        details = json.loads(row["details"])
        self.assertEqual((details["scored_new"], details["failed_new"], details["above"]), (1, 1, 1))


class RunSummary(unittest.TestCase):
    JOBS = [{"score": 75, "company": "Acme", "title": "Junior Engineer", "url": "https://example.com/1"},
            {"score": 64, "company": "Beta", "title": "Associate Engineer", "url": "https://example.com/2"}]

    def test_one_mail_per_run_goes_to_the_candidate_only(self):
        smtp = mock.MagicMock()
        with mock.patch.object(run.mail_sync, "credentials", return_value=("you@gmail.com", "secret")), \
                mock.patch.object(run.smtplib, "SMTP_SSL", return_value=smtp), redirect_stdout(io.StringIO()):
            run.mail_summary(self.JOBS, {"new": 40, "scored_new": 6}, {"recorded": 1, "pending": 0})
        sent = smtp.__enter__.return_value.send_message.call_args_list
        self.assertEqual(len(sent), 1)
        message = sent[0][0][0]
        self.assertEqual((message["From"], message["To"]), ("you@gmail.com", "you@gmail.com"))
        self.assertIn("2 משרות חדשות", message["Subject"])
        body = message.get_content()
        self.assertIn("https://example.com/2", body)
        self.assertIn("1 עדכונים נרשמו", body)

    def test_a_quiet_run_still_says_so_and_names_what_was_missed(self):
        subject, body = run.summary_text([], {"new": 3, "scored_new": 0, "failed_new": 2,
                                              "sources": {"linkedin": {"stopped": "HTTP 429"}}}, None)
        self.assertIn("אין משרות חדשות", subject)
        self.assertIn("2 נכשלו בדירוג", body)
        self.assertIn("לינקדאין", body)
        self.assertNotIn("קורות החיים והקבצים", body)
        self.assertNotIn("מכסת", subject)

    def test_jobs_beyond_the_files_quota_mark_the_subject(self):
        subject, body = run.summary_text(self.JOBS, {"new": 30, "files_left": 4, "files_limit": 10}, None)
        self.assertIn("מכסת הקבצים עברה", subject)
        self.assertIn("4 משרות מעל 50 יחכו", body)


class ConfirmationsAtACompanyAppliedToTwice(unittest.TestCase):
    def test_a_confirmation_goes_to_the_fresh_application_without_one(self):
        import mail_sync
        with tempfile.TemporaryDirectory() as folder:
            connection = store.connect(str(pathlib.Path(folder) / "jobs.db"))
            old = store.add_application(connection, "Example Ltd", "QA Engineer", None, "site", "2026-01-10")
            store.add_event(connection, old, "confirmation", "2026-01-10", "", source="mail", evidence="a")
            fresh = store.add_application(connection, "Example Ltd", "Backend Developer", None,
                                          "site", "2026-03-15")
            reading = mail_sync.Reading(kind="confirmation", company="Example Ltd", job_title="", summary="",
                                        confidence="high")
            mail = {"message_id": "b", "received_at": "2026-03-15", "sender": "Hiring team"}
            status, _, application, _ = mail_sync.decide(connection, mail, reading)
            self.assertEqual((status, application), ("recorded", fresh))
            connection.close()


class JobsAddedByHand(unittest.TestCase):
    def test_a_job_added_by_hand_stays_until_it_is_sent_or_removed(self):
        with tempfile.TemporaryDirectory() as folder:
            connection = store.connect(str(pathlib.Path(folder) / "jobs.db"))
            job = {"company": "Acme", "title": "Full Stack Developer", "location": "Tel Aviv, Israel",
                   "url": "https://www.linkedin.com/posts/someone_job-share-1", "description": "the post", "posted": ""}
            identifier = store.add_manual_job(connection, job)
            self.assertEqual([j["url"] for j in store.manual_jobs(connection)], [job["url"]])
            self.assertEqual(store.manual_jobs(connection)[0]["source"], "manual")
            store.dismiss_job(connection, identifier)
            self.assertEqual(store.manual_jobs(connection), [])
            connection.close()


class YearsWithADecimal(unittest.TestCase):
    def test_one_and_a_half_years_is_not_five(self):
        text = "דרישות: • 1.5-3 שנים בעבודה עם Python, עד 3 שנים בלבד • היכרות עם SQL"
        self.assertEqual(filter_jobs.required_years(text), 3)
        self.assertEqual(filter_jobs.required_years("Requirements: 2.5+ years of backend experience"), 2)


class LinkedInAfterTheRun(unittest.TestCase):
    def test_the_run_mail_says_linkedin_comes_later_not_that_it_was_skipped(self):
        _, body = run.summary_text([], {"new": 3, "linkedin_later": True,
                                        "sources": {"linkedin": {"stopped": "turned off for this run"}}}, None)
        self.assertIn("במייל נפרד", body)
        self.assertNotIn("לא נקרא", body)

    def test_linkedin_mail_lists_its_jobs(self):
        subject, body = run.linkedin_text([{"score": 70, "company": "Acme", "title": "Backend Engineer",
                                            "url": "https://example.com/1"}])
        self.assertIn("משרה חדשה אחת מעל 50", subject)
        self.assertIn("70 · Acme · Backend Engineer", body)

    def test_the_boards_jobs_are_kept_as_they_were_before_linkedin(self):
        job = fetch_jobs.Job(company="Acme", title="Backend Engineer", location="Tel Aviv, Israel", posted="",
                             url="https://example.com/1", description="the text")
        raw = []

        def complete(jobs, connection, read_linkedin, stats):
            jobs[0]["description"] = "changed"
            return jobs

        with mock.patch.object(fetch_jobs, "COMPANIES", [("Acme", "greenhouse", "acme")]), \
                mock.patch.object(fetch_jobs, "fetch_company", return_value=("Acme", [job], None)), \
                mock.patch.object(fetch_jobs, "matches", return_value=True), \
                mock.patch.object(scout, "complete", side_effect=complete) as completed,                 mock.patch.object(store, "manual_jobs", return_value=[]):
            run.collect("israel", connection=object(), read_linkedin=False, raw=raw)
        self.assertEqual(raw[0]["description"], "the text")
        self.assertFalse(completed.call_args.args[2])


class FilesForJobsAbove50(unittest.TestCase):
    def test_flagged_twice_and_ready_jobs_are_not_done_again(self):
        jobs = [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]
        refused = {"b": {"problems": ["unsupported: a claim"]}, "c": {"problems": ["הבדיקה לא הושלמה"]}}
        with mock.patch.object(run.store, "refused_approvals", return_value=refused), \
                mock.patch.object(run.tailor, "untailored", return_value=jobs), \
                mock.patch.object(run.store, "job_stem", side_effect=lambda j, c=None: j["id"]), \
                mock.patch.object(run.pathlib.Path, "is_file", lambda self: self.name == "d-cv.pdf"):
            waiting = run.files_waiting(None, jobs)
        # A check that failed to finish is tried again; a draft the audit flagged twice is not.
        self.assertEqual([j["id"] for j in waiting], ["a", "c"])


class SentDocuments(unittest.TestCase):
    def test_a_document_sent_twice_is_archived_once(self):
        import tracking
        with tempfile.TemporaryDirectory() as tmp:
            root, source = pathlib.Path(tmp) / "sent", pathlib.Path(tmp) / "Grades.pdf"
            source.write_bytes(b"%PDF first version")
            for title in ("First", "Second"):
                job = {"company": "Acme", "title": title, "url": "", "description": "text"}
                folder = pathlib.Path(tracking.freeze(job, "2026-11-11", pathlib.Path(tmp), root,
                                                      extra={"transcript.pdf": source}))
                self.assertFalse((folder / "transcript.pdf").exists())
                self.assertTrue((folder / tracking.REFERENCES).read_text(encoding="utf-8").startswith("transcript.pdf\t"))
            self.assertEqual(len(list((root / tracking.ARCHIVE).iterdir())), 1)
            source.write_bytes(b"%PDF second version")
            tracking.keep_document(source, root, "transcript.pdf")
            self.assertEqual(len(list((root / tracking.ARCHIVE).iterdir())), 2)


if __name__ == "__main__":
    unittest.main()


class DailyCheckAbove50(unittest.TestCase):
    URL = "https://il.linkedin.com/jobs/view/engineer-at-example-4400000001"

    def complete(self, score: int, read_at: str) -> tuple[list[dict], list[str]]:
        """Run the completion step on one Tech Map job whose text was read before, LinkedIn answering "closed"."""
        from collections import Counter
        connection = store.connect(":memory:")
        identifier = store.job_id(self.URL)
        connection.execute("INSERT INTO jobs (id, company, title, location, url, description, first_seen, last_seen)"
                           " VALUES (?, 'Example', 'Engineer', 'Israel', ?, 'The text read before.', ?, ?)",
                           (identifier, self.URL, read_at, read_at))
        connection.execute("INSERT INTO scores (job_id, rubric, model, score, scored_at) VALUES (?, 'r', 'm', ?, ?)",
                           (identifier, score, read_at))
        connection.execute("INSERT INTO map_texts (url, source, result, at) VALUES (?, 'devjobs', 'text', ?)",
                           (self.URL, read_at))
        job = {"company": "Example", "title": "Engineer", "location": "Israel", "url": self.URL,
               "description": scout.MAP_NOTE, "posted": "", "source": "techmap"}
        asked = []
        with mock.patch.object(scout.linkedin, "read", side_effect=lambda n: asked.append(n) or {"result": "closed"}), \
                mock.patch.object(scout, "search_linkedin", return_value={"asked": 0}), \
                mock.patch.object(scout, "searched_jobs", return_value=([], Counter(), 0)), \
                mock.patch.object(scout, "read_alerts", return_value={}), \
                mock.patch.object(scout.devjobs, "full_text", return_value=("", "")), \
                mock.patch("time.sleep"):
            kept = scout.complete([job], connection, stats={})
        return kept, asked

    def test_a_job_above_50_read_yesterday_is_asked_again_and_dropped_when_closed(self):
        kept, asked = self.complete(64, "2026-01-01T10:00:00+00:00")
        self.assertEqual(asked, ["4400000001"])
        self.assertEqual(kept, [])

    def test_a_job_below_50_waits_for_the_weekly_check(self):
        kept, asked = self.complete(40, "2026-01-01T10:00:00+00:00")
        self.assertEqual(asked, [])
        self.assertEqual(len(kept), 1)


class LinkCheck(unittest.TestCase):
    def test_linkedin_links_are_not_probed(self):
        import report
        jobs = [{"id": "a", "url": "https://il.linkedin.com/jobs/view/engineer-at-example-4400000001"},
                {"id": "b", "url": "https://boards.example.com/jobs/1"}]
        with mock.patch.object(report, "link_is_alive", return_value=False) as probe:
            alive = report.check_links(jobs)
        self.assertEqual(alive, {"b": False})
        self.assertEqual([c.args[0] for c in probe.call_args_list], ["https://boards.example.com/jobs/1"])


class LinkedInRefusals(unittest.TestCase):
    def setUp(self):
        linkedin.slowdown, linkedin.passed_in_a_row = 1.0, 0

    def answers(self, *codes):
        """An opener that refuses with each code in turn, then serves a page."""
        import io
        import urllib.error
        replies = list(codes)

        def open_page(request, timeout=0):
            if replies:
                raise urllib.error.HTTPError(request.full_url, replies.pop(0), "refused", {"Server": "cloudflare"}, None)
            page = mock.MagicMock()
            page.__enter__.return_value = page
            page.geturl.return_value = request.full_url
            page.read.return_value = b"<html>the job</html>"
            return page
        return open_page

    def test_two_refusals_are_waited_out_and_slow_the_rest_of_the_run(self):
        with mock.patch.object(linkedin.OPENER, "open", side_effect=self.answers(429, 429)), \
                mock.patch("time.sleep") as sleep:
            self.assertEqual(linkedin.ask("https://www.linkedin.com/jobs-guest/x"), "<html>the job</html>")
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [15 * 60, 30 * 60])
        self.assertEqual(linkedin.slowdown, 3.0)

    def test_five_pages_in_a_row_bring_back_the_normal_pace(self):
        with mock.patch.object(linkedin.OPENER, "open", side_effect=self.answers(429)), mock.patch("time.sleep"):
            linkedin.ask("https://www.linkedin.com/jobs-guest/x")
            for _ in range(3):
                linkedin.ask("https://www.linkedin.com/jobs-guest/x")
            self.assertEqual(linkedin.slowdown, 3.0)
            linkedin.ask("https://www.linkedin.com/jobs-guest/x")
        self.assertEqual(linkedin.slowdown, 1.0)

    def test_the_third_refusal_stops_and_says_who_refused(self):
        with mock.patch.object(linkedin.OPENER, "open", side_effect=self.answers(429, 429, 429)), \
                mock.patch("time.sleep"):
            with self.assertRaises(linkedin.Refused) as refused:
                linkedin.ask("https://www.linkedin.com/jobs-guest/x")
        self.assertEqual(str(refused.exception), "HTTP 429, Server cloudflare")

    def test_a_job_taken_down_is_not_a_refusal(self):
        with mock.patch.object(linkedin.OPENER, "open", side_effect=self.answers(404)), \
                mock.patch("time.sleep") as sleep:
            self.assertEqual(linkedin.read("4400000001"), {"result": "gone"})
        sleep.assert_not_called()


class TextReadButNotSaved(unittest.TestCase):
    def test_a_text_read_in_a_run_that_stopped_before_saving_it_is_read_again(self):
        from collections import Counter
        connection = store.connect(":memory:")
        url = "https://il.linkedin.com/jobs/view/developer-at-example-4400000003"
        connection.execute("INSERT INTO map_texts (url, source, result, at) VALUES (?, 'linkedin', 'text', ?)",
                           (url, "2026-01-01T10:00:00+00:00"))
        job = {"company": "Example", "title": "Backend Developer", "location": "Israel", "url": url,
               "description": scout.MAP_NOTE, "posted": "", "source": "techmap"}
        asked = []
        with mock.patch.object(scout.linkedin, "read",
                               side_effect=lambda n: asked.append(n) or {"result": "text", "text": "the text", "posted": ""}), \
                mock.patch.object(scout, "search_linkedin", return_value={"asked": 0}), \
                mock.patch.object(scout, "searched_jobs", return_value=([], Counter(), 0)), \
                mock.patch.object(scout, "read_alerts", return_value={}), \
                mock.patch.object(scout.devjobs, "full_text", return_value=("", "")), \
                mock.patch("time.sleep"), redirect_stdout(io.StringIO()):
            kept = scout.complete([job], connection, stats={})
        self.assertEqual(asked, ["4400000003"])
        self.assertEqual(kept[0]["description"], "the text")

    def test_a_search_job_read_before_the_search_keeps_its_text_after_the_search(self):
        from collections import Counter
        connection = store.connect(":memory:")
        from_devjobs = "https://il.linkedin.com/jobs/view/developer-at-example-4400000004"
        from_linkedin = "https://il.linkedin.com/jobs/view/engineer-at-example-4400000005"

        def listed(*_):
            # Each call builds its jobs anew, as searched_jobs does from the stored search rows.
            return ([{"company": "Example", "title": "Backend Developer", "location": "Israel", "url": url,
                      "description": scout.SEARCH_NOTE, "posted": "", "source": "linkedin",
                      "listed_at": "2026-01-01T10:00:00+00:00"} for url in (from_devjobs, from_linkedin)],
                    Counter(), 2)

        with mock.patch.object(scout.linkedin, "read",
                               return_value={"result": "text", "text": "the linkedin text", "posted": ""}), \
                mock.patch.object(scout, "search_linkedin", return_value={"asked": 16, "listed": 0}), \
                mock.patch.object(scout, "searched_jobs", side_effect=listed), \
                mock.patch.object(scout, "read_alerts", return_value={}), \
                mock.patch.object(scout.devjobs, "full_text",
                                  side_effect=lambda url: ("the devjobs text", "") if url == from_devjobs else ("", "")), \
                mock.patch("time.sleep"), redirect_stdout(io.StringIO()):
            kept = scout.complete([], connection, stats={})
        self.assertEqual({j["url"]: j["description"] for j in kept},
                         {from_devjobs: "the devjobs text", from_linkedin: "the linkedin text"})


class SearchSinceTheLastSearch(unittest.TestCase):
    NOW = scout.datetime(2026, 11, 29, 12, 0, tzinfo=scout.timezone.utc)

    def test_a_query_never_searched_asks_for_two_days(self):
        self.assertEqual(scout.search_window(None, self.NOW), 2 * 86400)

    def test_a_day_later_asks_for_that_day_and_the_margin(self):
        self.assertEqual(scout.search_window("2026-11-28T12:00:00+00:00", self.NOW), 36 * 3600)

    def test_a_week_off_asks_for_a_week_at_most(self):
        self.assertEqual(scout.search_window("2026-11-01T12:00:00+00:00", self.NOW), 7 * 86400)

    def test_a_query_that_failed_keeps_its_old_start_and_the_rest_move_on(self):
        connection = store.connect(":memory:")
        store.set_meta(connection, "linkedin_searched",
                       json.dumps({q: "2026-11-28T12:00:00+00:00" for q in linkedin.QUERIES}))
        asked = []

        def search(query, start, seconds):
            asked.append((query, start, seconds))
            if query == linkedin.QUERIES[1]:
                raise ValueError("bad page")
            return [{"url": f"https://il.linkedin.com/jobs/view/44000000{len(asked):02d}", "title": "t",
                     "company": "c", "location": "Israel", "posted": ""}] * 3

        with mock.patch.object(scout.linkedin, "search", side_effect=search), redirect_stdout(io.StringIO()):
            got = scout.search_linkedin(connection, lambda: None)
        searched = json.loads(store.get_meta(connection, "linkedin_searched"))
        self.assertEqual(searched[linkedin.QUERIES[1]], "2026-11-28T12:00:00+00:00")
        self.assertGreater(searched[linkedin.QUERIES[0]], "2026-11-28T12:00:00+00:00")
        # A page with fewer than ten jobs means no second page is asked for.
        self.assertEqual(got["asked"], len(linkedin.QUERIES))
        # Each query asked from its last search, not for the two days of a query never searched.
        self.assertTrue(all(seconds < 2 * 86400 for _, _, seconds in asked))


class LinkedInOrder(unittest.TestCase):
    def test_waiting_texts_then_the_search_then_the_check_of_jobs_above_50(self):
        from collections import Counter
        connection = store.connect(":memory:")
        old = "2026-01-01T10:00:00+00:00"
        above = "https://il.linkedin.com/jobs/view/engineer-at-example-4400000001"
        waiting = "https://il.linkedin.com/jobs/view/developer-at-example-4400000002"
        connection.execute("INSERT INTO jobs (id, company, title, location, url, description, first_seen, last_seen)"
                           " VALUES (?, 'Example', 'Engineer', 'Israel', ?, 'The text read before.', ?, ?)",
                           (store.job_id(above), above, old, old))
        connection.execute("INSERT INTO scores (job_id, rubric, model, score, scored_at) VALUES (?, 'r', 'm', 64, ?)",
                           (store.job_id(above), old))
        connection.execute("INSERT INTO map_texts (url, source, result, at) VALUES (?, 'devjobs', 'text', ?)", (above, old))
        jobs = [{"company": "Example", "title": title, "location": "Israel", "url": url,
                 "description": scout.MAP_NOTE, "posted": "", "source": "techmap"}
                for title, url in (("Engineer", above), ("Backend Developer", waiting))]
        calls = []
        with mock.patch.object(scout.linkedin, "read",
                               side_effect=lambda n: calls.append(n) or {"result": "text", "text": "x" * 300, "posted": ""}), \
                mock.patch.object(scout, "search_linkedin",
                                  side_effect=lambda *a: calls.append("search") or {"asked": 16, "listed": 0}), \
                mock.patch.object(scout, "searched_jobs", return_value=([], Counter(), 0)), \
                mock.patch.object(scout, "read_alerts", return_value={}), \
                mock.patch.object(scout.devjobs, "full_text", return_value=("", "")), \
                mock.patch("time.sleep"):
            scout.complete(jobs, connection, stats={})
        self.assertEqual(calls, ["4400000002", "search", "4400000001"])
