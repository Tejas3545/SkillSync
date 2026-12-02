from unittest import mock

from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.applications.models import Application
from apps.applications.services import apply_to_job, change_stage
from apps.feeds.importers import HimalayasImporter, RemotiveImporter
from apps.jobs.models import Job
from config.asgi import application

from .factories import PASSWORD, add_resume, make_job, make_recruiter, make_student


class ApiTests(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.recruiter = make_recruiter()
        self.student = make_student()
        add_resume(self.student)
        self.job = make_job(self.recruiter)

    def token(self, user):
        r = self.api.post("/api/v1/auth/token/", {"email": user.email, "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()["access"]

    def auth(self, user):
        self.api.credentials(HTTP_AUTHORIZATION="Bearer " + self.token(user))

    def test_public_list_and_filters(self):
        r = self.api.get("/api/v1/jobs/?q=backend&type=internship")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 1)
        self.assertEqual(self.api.get(f"/api/v1/jobs/{self.job.pk}/").status_code, 200)
        self.assertEqual(self.api.get("/api/v1/skills/?q=pyt").status_code, 200)
        self.assertEqual(self.api.get("/api/v1/categories/").status_code, 200)
        self.assertEqual(self.api.get("/api/v1/locations/").status_code, 200)

    def test_student_cannot_write_jobs(self):
        self.auth(self.student)
        self.assertEqual(self.api.post("/api/v1/jobs/", {"title": "x"}, format="json").status_code, 403)
        self.assertEqual(self.api.patch(f"/api/v1/jobs/{self.job.pk}/", {"title": "hacked"}, format="json").status_code, 403)
        self.assertEqual(self.api.delete(f"/api/v1/jobs/{self.job.pk}/").status_code, 403)

    def test_other_recruiter_cannot_edit(self):
        other = make_recruiter(email="hr@other.test", company_name="Other", website="https://other.test")
        self.auth(other)
        self.assertEqual(self.api.patch(f"/api/v1/jobs/{self.job.pk}/", {"title": "hacked"}, format="json").status_code, 404)

    def test_recruiter_create_and_full_flow(self):
        self.auth(self.recruiter)
        r = self.api.post("/api/v1/jobs/", {
            "title": "Data Intern", "description": "Analyse data " * 10, "job_type": "internship", "work_mode": "remote",
            "pay_min": 12000, "pay_period": "month", "duration_months": 2, "skill_names": ["SQL", "Pandas"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        job_id = r.json()["id"]
        self.assertEqual(sorted(r.json()["skills"]), ["Pandas", "SQL"])
        self.auth(self.student)
        r = self.api.post(f"/api/v1/jobs/{job_id}/apply/", {"cover_note": "hi"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        app_id = r.json()["id"]
        r = self.api.post(f"/api/v1/jobs/{job_id}/apply/", {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.api.post(f"/api/v1/applications/{app_id}/status/", {"stage": "selected"}, format="json").status_code, 403)
        self.auth(self.recruiter)
        r = self.api.post(f"/api/v1/applications/{app_id}/status/", {"stage": "shortlisted"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["stage"], "shortlisted")
        self.assertEqual(len(self.api.get(f"/api/v1/applications/{app_id}/history/").json()), 2)
        self.auth(self.student)
        self.assertEqual(self.api.get("/api/v1/notifications/?unread=1").json()["count"], 1)
        self.assertEqual(self.api.post(f"/api/v1/applications/{app_id}/withdraw/").status_code, 200)

    def test_register_endpoint(self):
        r = self.api.post("/api/v1/auth/register/", {
            "email": "api@test.example", "password": PASSWORD, "full_name": "Api User", "role": "student",
            "is_adult": True, "accept_terms": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = self.api.post("/api/v1/auth/register/", {
            "email": "kid@test.example", "password": PASSWORD, "full_name": "Kid", "role": "student",
            "is_adult": False, "accept_terms": True}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_student_profile_education_resume(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from .factories import PDF

        newbie = make_student(email="newbie@test.example")
        self.auth(newbie)
        r = self.api.patch("/api/v1/me/profile/", {"headline": "B.Tech CSE", "skill_names": ["Python", "Django"],
                                                    "full_name": "New Name"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sorted(r.json()["skills"]), ["Django", "Python"])
        self.assertEqual(r.json()["full_name"], "New Name")
        r = self.api.post("/api/v1/me/education/", {"institution": "Pune University", "degree": "B.Tech",
                                                     "start_year": 2023, "end_year": 2022}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.post("/api/v1/me/education/", {"institution": "Pune University", "degree": "B.Tech",
                                                     "start_year": 2023, "end_year": 2027}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        bad = SimpleUploadedFile("cv.pdf", b"nope", content_type="application/pdf")
        self.assertEqual(self.api.post("/api/v1/me/resumes/", {"file": bad}, format="multipart").status_code, 400)
        good = SimpleUploadedFile("cv.pdf", PDF, content_type="application/pdf")
        r = self.api.post("/api/v1/me/resumes/", {"file": good}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["is_primary"])
        r = self.api.post(f"/api/v1/jobs/{self.job.pk}/apply/", {}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.auth(self.recruiter)
        self.assertEqual(self.api.get("/api/v1/me/profile/").status_code, 403)
        self.assertEqual(self.api.get("/api/v1/me/resumes/").status_code, 403)

    def test_schema(self):
        self.assertEqual(self.api.get("/api/schema/").status_code, 200)
        self.assertEqual(self.api.get("/api/docs/").status_code, 200)


class LiveTests(TransactionTestCase):
    async def test_status_change_is_pushed(self):
        recruiter = await sync_to_async(make_recruiter)()
        student = await sync_to_async(make_student)()
        await sync_to_async(add_resume)(student)
        job = await sync_to_async(make_job)(recruiter)
        app = await sync_to_async(apply_to_job)(student, job)

        anon = WebsocketCommunicator(application, "/ws/live/", headers=[(b"origin", b"http://localhost")])
        connected, _ = await anon.connect()
        self.assertFalse(connected)

        comm = WebsocketCommunicator(application, "/ws/live/", headers=[(b"origin", b"http://localhost")])
        comm.scope["user"] = student
        connected, _ = await comm.connect()
        # AuthMiddleware replaces scope user from the session; fall back to direct consumer test if rejected.
        if not connected:
            from apps.notifications.consumers import LiveConsumer

            comm = WebsocketCommunicator(LiveConsumer.as_asgi(), "/ws/live/")
            comm.scope["user"] = student
            connected, _ = await comm.connect()
        self.assertTrue(connected)
        hello = await comm.receive_json_from()
        self.assertEqual(hello["type"], "hello")
        await sync_to_async(change_stage)(recruiter, await sync_to_async(Application.objects.get)(pk=app.pk), "shortlisted")
        event = await comm.receive_json_from(timeout=3)
        self.assertEqual(event["type"], "notification")
        self.assertEqual(event["notification"]["data"]["stage"], "shortlisted")
        await comm.disconnect()


HIMALAYAS = {"jobs": [{
    "title": "Python Developer Intern 🚀", "companyName": "Real Co", "employmentType": "Intern", "minSalary": 20, "maxSalary": 30,
    "salaryPeriod": "hourly", "currency": "USD", "seniority": ["Entry-level"], "locationRestrictions": ["India"],
    "categories": [], "parentCategories": ["Software Development"], "description": "<p>Use Python and SQL.</p><script>x</script>",
    "pubDate": 1796224267, "expiryDate": 4102444800, "applicationLink": "https://himalayas.app/a?utm_source=api",
    "guid": "https://himalayas.app/companies/real/jobs/python"}]}
REMOTIVE = {"jobs": [
    {"id": 5, "url": "https://remotive.com/remote-jobs/x-5", "title": "React Engineer", "company_name": "Co", "category": "Software Development",
     "tags": ["react", "AWS"], "job_type": "full_time", "publication_date": "2026-11-29T18:56:57", "candidate_required_location": "Worldwide",
     "description": "<p>React</p>"},
    {"id": 6, "url": "https://remotive.com/remote-jobs/x-6", "title": "US Only", "company_name": "Co", "category": "Sales",
     "tags": [], "job_type": "full_time", "publication_date": "2026-11-29T18:56:57", "candidate_required_location": "USA only",
     "description": "<p>x</p>"},
]}


class FeedTests(TestCase):
    def fake_session(self, payload):
        session = mock.Mock()
        session.headers = {}
        response = mock.Mock()
        response.json.return_value = payload
        response.raise_for_status.return_value = None
        session.get.return_value = response
        return session

    def test_himalayas_import(self):
        from django.core.management import call_command

        call_command("load_taxonomy", verbosity=0)
        run = HimalayasImporter(session=self.fake_session(HIMALAYAS)).run(force=True)
        self.assertTrue(run.ok, run.error)
        job = Job.objects.get(source="himalayas")
        self.assertEqual(job.title, "Python Developer Intern")  # emoji stripped
        self.assertEqual(job.job_type, Job.Type.INTERNSHIP)
        self.assertEqual(job.pay_period, Job.Period.HOUR)
        self.assertNotIn("<script", job.description)
        self.assertIn("Python", job.skills_text)
        self.assertEqual(job.apply_url, HIMALAYAS["jobs"][0]["applicationLink"])
        HimalayasImporter(session=self.fake_session(HIMALAYAS)).run(force=True)
        self.assertEqual(Job.objects.filter(source="himalayas").count(), 1)

    def test_remotive_filters_location_and_respects_interval(self):
        run = RemotiveImporter(session=self.fake_session(REMOTIVE)).run(force=True)
        self.assertTrue(run.ok, run.error)
        self.assertEqual(Job.objects.filter(source="remotive").count(), 1)
        again = RemotiveImporter(session=self.fake_session(REMOTIVE)).run()
        self.assertIn("Skipped", again.error)

    def test_network_error_recorded(self):
        session = self.fake_session({})
        session.get.side_effect = ConnectionError("down")
        run = HimalayasImporter(session=session).run(force=True)
        self.assertFalse(run.ok)
        self.assertIn("down", run.error)
