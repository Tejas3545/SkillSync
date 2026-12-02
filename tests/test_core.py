from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Resume, User
from apps.applications.models import Application, ApplicationEvent, Stage
from apps.applications.services import ApplicationError, apply_to_job, change_stage, match_for, withdraw
from apps.jobs.models import Job
from apps.jobs.search import search_jobs
from apps.moderation.models import Report
from apps.notifications.models import Notification

from .factories import PASSWORD, PDF, add_resume, make_admin, make_job, make_recruiter, make_student


class ServiceTests(TestCase):
    def setUp(self):
        self.recruiter = make_recruiter()
        self.student = make_student(skills=["Python"])
        add_resume(self.student)
        self.job = make_job(self.recruiter)

    def test_apply_creates_event_and_notifies_recruiter(self):
        app = apply_to_job(self.student, self.job)
        self.assertEqual(app.stage, Stage.APPLIED)
        self.assertEqual(ApplicationEvent.objects.filter(application=app).count(), 1)
        self.assertTrue(Notification.objects.filter(recipient=self.recruiter, kind="new_application").exists())

    def test_duplicate_apply_rejected(self):
        apply_to_job(self.student, self.job)
        with self.assertRaises(ApplicationError):
            apply_to_job(self.student, self.job)

    def test_cannot_apply_closed_or_external_or_without_resume(self):
        self.job.status = Job.Status.CLOSED
        self.job.save()
        with self.assertRaises(ApplicationError):
            apply_to_job(self.student, self.job)
        ext = make_job(self.recruiter, title="Remote role", origin=Job.Origin.EXTERNAL, source="remotive", external_id="1")
        with self.assertRaises(ApplicationError):
            apply_to_job(self.student, ext)
        other = make_student(email="noresume@test.example")
        open_job = make_job(self.recruiter, title="Another")
        with self.assertRaises(ApplicationError):
            apply_to_job(other, open_job)

    def test_recruiter_cannot_apply(self):
        with self.assertRaises(ApplicationError):
            apply_to_job(self.recruiter, self.job)

    def test_change_stage_only_by_owner(self):
        app = apply_to_job(self.student, self.job)
        other = make_recruiter(email="hr@other.test", company_name="Other Co", website="https://other.test")
        with self.assertRaises(ApplicationError):
            change_stage(other, app, Stage.SHORTLISTED)
        change_stage(self.recruiter, app, Stage.SHORTLISTED)
        app.refresh_from_db()
        self.assertEqual(app.stage, Stage.SHORTLISTED)
        note = Notification.objects.get(recipient=self.student, kind="status")
        self.assertEqual(note.data["stage"], "shortlisted")
        steps = app.steps()
        self.assertEqual([s["state"] for s in steps], ["done", "now", ""])

    def test_withdraw_blocks_further_changes(self):
        app = apply_to_job(self.student, self.job)
        withdraw(self.student, app)
        app.refresh_from_db()
        with self.assertRaises(ApplicationError):
            change_stage(self.recruiter, app, Stage.SELECTED)

    def test_match_score(self):
        match = match_for(self.student, self.job)
        self.assertEqual(len(match.have), 1)
        self.assertEqual([s.name for s in match.missing], ["SQL"])
        self.assertEqual(match.percent, 50)

    def test_search_finds_by_title_and_skill(self):
        self.assertIn(self.job, search_jobs(Job.objects.visible(), "backend"))
        self.assertIn(self.job, search_jobs(Job.objects.visible(), "sql"))
        self.assertNotIn(self.job, search_jobs(Job.objects.visible(), "plumber"))

    def test_visible_excludes_past_deadline(self):
        self.job.apply_deadline = timezone.localdate() - timedelta(days=1)
        self.job.save()
        self.assertNotIn(self.job, Job.objects.visible())

    def test_recruiter_verified_by_domain(self):
        self.assertTrue(self.recruiter.recruiter_profile.company.is_verified)
        gmail = make_recruiter(email="someone@gmail.com", company_name="Gmail Co", website="https://gmail.com")
        self.assertFalse(gmail.recruiter_profile.company.is_verified)


class WebFlowTests(TestCase):
    def setUp(self):
        self.recruiter = make_recruiter()
        self.student = make_student(skills=["Python"])
        self.job = make_job(self.recruiter)

    def test_public_pages(self):
        for url in ["/", "/jobs/", "/jobs/?q=backend&type=internship&sort=pay", self.job.get_absolute_url(),
                    "/about/data/", "/privacy/", "/terms/", "/account/login/", "/account/register/",
                    "/account/password/reset/", "/healthz", self.job.company.get_absolute_url()]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_results_partial(self):
        r = self.client.get("/jobs/?q=backend", HTTP_X_PARTIAL="results")
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "<html")
        self.assertContains(r, "Backend Intern")

    def test_register_student_and_recruiter(self):
        r = self.client.post(reverse("accounts:register"), {
            "role": "student", "full_name": "New Person", "email": "new@test.example",
            "password": PASSWORD, "is_adult": "on", "accept_terms": "on"})
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(email="new@test.example")
        self.assertTrue(hasattr(user, "student_profile"))
        self.client.logout()
        r = self.client.post(reverse("accounts:register"), {
            "role": "recruiter", "full_name": "Hiring Person", "email": "jobs@startup.test",
            "password": PASSWORD, "company_name": "Startup", "company_website": "https://startup.test",
            "is_adult": "on", "accept_terms": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(User.objects.get(email="jobs@startup.test").recruiter_profile.company.is_verified)

    def test_register_requires_adult_and_company(self):
        r = self.client.post(reverse("accounts:register"), {
            "role": "recruiter", "full_name": "X", "email": "x@test.example", "password": PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(email="x@test.example").exists())

    def test_login_logout_and_open_redirect(self):
        r = self.client.post(reverse("accounts:login") + "?next=https://evil.example/", {
            "username": self.student.email, "password": PASSWORD, "next": "https://evil.example/"})
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("evil.example", r["Location"])
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertEqual(self.client.post(reverse("accounts:logout")).status_code, 302)

    @override_settings(LOGIN_ATTEMPT_LIMIT=2)
    def test_login_throttle(self):
        for _ in range(2):
            self.client.post(reverse("accounts:login"), {"username": self.student.email, "password": "wrong"})
        r = self.client.post(reverse("accounts:login"), {"username": self.student.email, "password": PASSWORD})
        self.assertEqual(r.status_code, 429)

    def test_student_pages_and_role_guard(self):
        self.client.force_login(self.student)
        for url in ["/dashboard/", "/applications/student/", "/applications/mine/", "/account/profile/",
                    "/jobs/saved/", "/notifications/", "/account/settings/", "/account/settings/export/",
                    "/applications/deadlines.ics", "/notifications/unread.json"]:
            with self.subTest(url=url):
                self.assertIn(self.client.get(url).status_code, (200, 302))
        self.assertEqual(self.client.get("/applications/recruiter/").status_code, 403)
        self.assertEqual(self.client.get("/jobs/new/").status_code, 403)
        self.assertEqual(self.client.get("/console/").status_code, 403)

    def test_resume_upload_validation_and_apply_flow(self):
        self.client.force_login(self.student)
        bad = SimpleUploadedFile("cv.pdf", b"not a pdf", content_type="application/pdf")
        self.client.post(reverse("accounts:resume_upload"), {"file": bad, "consent": "on"})
        self.assertFalse(Resume.objects.exists())
        good = SimpleUploadedFile("cv.pdf", PDF, content_type="application/pdf")
        self.client.post(reverse("accounts:resume_upload"), {"file": good, "consent": "on"})
        resume = Resume.objects.get()
        self.assertTrue(resume.is_primary)
        r = self.client.post(reverse("applications:apply", args=[self.job.slug]), {"resume": resume.pk, "cover_note": "Keen"})
        self.assertRedirects(r, reverse("applications:mine"))
        app = Application.objects.get()
        # resume access: owner yes, job's recruiter yes, other recruiter no, anonymous redirected
        self.assertEqual(self.client.get(reverse("accounts:resume", args=[resume.pk])).status_code, 200)
        self.client.force_login(self.recruiter)
        r = self.client.get(reverse("accounts:resume", args=[resume.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        other = make_recruiter(email="hr@other.test", company_name="Other", website="https://other.test")
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("accounts:resume", args=[resume.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("applications:candidate", args=[app.pk])).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("accounts:resume", args=[resume.pk])).status_code, 302)

    def test_recruiter_flow(self):
        add_resume(self.student)
        app = apply_to_job(self.student, self.job)
        self.client.force_login(self.recruiter)
        for url in ["/applications/recruiter/", reverse("applications:pipeline", args=[self.job.slug]),
                    reverse("applications:candidate", args=[app.pk]), "/jobs/new/", reverse("jobs:edit", args=[self.job.slug]),
                    "/account/company/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(reverse("applications:set_stage", args=[app.pk]), {"stage": "selected"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["stage"], "selected")
        r = self.client.post(reverse("applications:set_stage", args=[app.pk]), {"stage": "bogus"}, HTTP_ACCEPT="application/json")
        self.assertEqual(r.status_code, 400)
        # cannot delete a listing with applicants
        self.client.post(reverse("jobs:delete", args=[self.job.slug]))
        self.assertTrue(Job.objects.filter(pk=self.job.pk).exists())

    def test_post_job_form(self):
        self.client.force_login(self.recruiter)
        from apps.taxonomy.models import Category, Location
        cat = Category.objects.get(slug="software-engineering")
        loc = Location.objects.get(slug="pune-maharashtra")
        data = {"title": "Frontend Intern", "job_type": "internship", "category": cat.pk, "work_mode": "onsite",
                "location": loc.pk, "experience": "fresher", "openings": 2, "pay_min": "", "pay_max": "",
                "pay_period": "month", "duration_months": 3, "description": "x" * 100, "skills_input": "React, CSS", "publish": "on"}
        r = self.client.post("/jobs/new/", data)
        self.assertEqual(r.status_code, 200)  # pay missing and not unpaid -> error
        data["pay_min"] = 8000
        r = self.client.post("/jobs/new/", data)
        self.assertEqual(r.status_code, 302)
        job = Job.objects.get(title="Frontend Intern")
        self.assertEqual(sorted(job.skills.values_list("name", flat=True)), ["CSS", "React"])
        self.assertIn("React", job.skills_text)

    def test_report_and_console_moderation(self):
        self.client.force_login(self.student)
        self.client.post(reverse("moderation:report_job", args=[self.job.slug]), {"reason": "scam"})
        report = Report.objects.get()
        admin = make_admin()
        self.client.force_login(admin)
        for url in ["/console/", "/console/users/", "/console/companies/", "/console/jobs/", "/console/reports/", "/console/feeds/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.client.post(reverse("console:report_resolve", args=[report.pk]), {"action": "remove"})
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, Job.Status.REMOVED)
        self.client.logout()
        self.assertEqual(self.client.get(self.job.get_absolute_url()).status_code, 404)

    def test_delete_account(self):
        self.client.force_login(self.student)
        self.client.post(reverse("accounts:account"), {"password": PASSWORD})
        self.assertFalse(User.objects.filter(pk=self.student.pk).exists())

    def test_security_headers(self):
        r = self.client.get("/")
        self.assertIn("script-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
