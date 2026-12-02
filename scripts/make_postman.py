"""Generates docs/postman/*: the Postman collection, its environments and the tiny sample PDF it uploads.

    python scripts/make_postman.py
"""

import json
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "postman"


def req(name, method, path, body=None, auth=None, tests=(), pre=None, form=None):
    item = {"name": name, "request": {"method": method, "header": [], "url": "{{baseUrl}}" + path}}
    if auth:
        item["request"]["auth"] = {"type": "bearer", "bearer": [{"key": "token", "value": "{{" + auth + "}}", "type": "string"}]}
    else:
        item["request"]["auth"] = {"type": "noauth"}
    if body is not None:
        item["request"]["header"].append({"key": "Content-Type", "value": "application/json"})
        item["request"]["body"] = {"mode": "raw", "raw": json.dumps(body, indent=2)}
    if form is not None:
        item["request"]["body"] = {"mode": "formdata", "formdata": form}
    events = []
    if pre:
        events.append({"listen": "prerequest", "script": {"type": "text/javascript", "exec": pre}})
    if tests:
        events.append({"listen": "test", "script": {"type": "text/javascript", "exec": list(tests)}})
    if events:
        item["event"] = events
    return item


def status(code):
    return f'pm.test("status is {code}", function () {{ pm.response.to.have.status({code}); }});'


def check(label, expr):
    return f'pm.test("{label}", function () {{ {expr}; }});'


FOLDERS = [
    ("Health and public data", [
        req("Health check", "GET", "/healthz", tests=[status(200), check("says ok", 'pm.expect(pm.response.text()).to.eql("ok")')]),
        req("List open roles", "GET", "/api/v1/jobs/", tests=[
            status(200), check("paginated list", 'pm.expect(pm.response.json()).to.have.property("results")')]),
        req("Search internships for python", "GET", "/api/v1/jobs/?q=python&type=internship&sort=newest", tests=[
            status(200),
            'pm.response.json().results.forEach(function (j) { pm.test("internship: " + j.title, function () { pm.expect(j.job_type).to.eql("internship"); }); });']),
        req("Skills autocomplete", "GET", "/api/v1/skills/?q=py", tests=[status(200), check("returns a list", 'pm.expect(pm.response.json()).to.be.an("array")')]),
        req("Categories", "GET", "/api/v1/categories/", tests=[status(200)]),
        req("Locations", "GET", "/api/v1/locations/", tests=[status(200)]),
        req("OpenAPI schema", "GET", "/api/schema/", tests=[status(200)]),
    ]),
    ("Accounts and tokens", [
        req("Register a student", "POST", "/api/v1/auth/register/",
            body={"email": "{{studentEmail}}", "password": "{{password}}", "full_name": "Postman Student", "role": "student",
                  "is_adult": True, "accept_terms": True},
            pre=["const run = Date.now();",
                 'pm.collectionVariables.set("studentEmail", "postman-student-" + run + "@example.com");',
                 'pm.collectionVariables.set("recruiterEmail", "postman-recruiter-" + run + "@example.com");'],
            tests=[status(201)]),
        req("Register a recruiter", "POST", "/api/v1/auth/register/",
            body={"email": "{{recruiterEmail}}", "password": "{{password}}", "full_name": "Postman Recruiter", "role": "recruiter",
                  "company_name": "Postman Check Company", "company_website": "https://example.com", "is_adult": True, "accept_terms": True},
            tests=[status(201)]),
        req("Rejects sign-up under 18", "POST", "/api/v1/auth/register/",
            body={"email": "under18@example.com", "password": "{{password}}", "full_name": "Minor", "role": "student",
                  "is_adult": False, "accept_terms": True},
            tests=[status(400)]),
        req("Student token", "POST", "/api/v1/auth/token/", body={"email": "{{studentEmail}}", "password": "{{password}}"},
            tests=[status(200), 'pm.collectionVariables.set("studentToken", pm.response.json().access);',
                   'pm.collectionVariables.set("studentRefresh", pm.response.json().refresh);']),
        req("Recruiter token", "POST", "/api/v1/auth/token/", body={"email": "{{recruiterEmail}}", "password": "{{password}}"},
            tests=[status(200), 'pm.collectionVariables.set("recruiterToken", pm.response.json().access);']),
        req("Wrong password is refused", "POST", "/api/v1/auth/token/", body={"email": "{{studentEmail}}", "password": "not-the-password"},
            tests=[status(401)]),
        req("Refresh the student token", "POST", "/api/v1/auth/token/refresh/", body={"refresh": "{{studentRefresh}}"},
            tests=[status(200), 'pm.collectionVariables.set("studentToken", pm.response.json().access);']),
        req("Who am I", "GET", "/api/v1/me/", auth="studentToken",
            tests=[status(200), check("role is student", 'pm.expect(pm.response.json().role).to.eql("student")')]),
        req("Anonymous cannot read /me", "GET", "/api/v1/me/", tests=[status(401)]),
    ]),
    ("Student profile", [
        req("Update profile and skills", "PATCH", "/api/v1/me/profile/", auth="studentToken",
            body={"headline": "Final-year B.Tech, Computer Science", "skill_names": ["Python", "SQL", "Git"]},
            tests=[status(200), check("skills saved", 'pm.expect(pm.response.json().skills).to.include.members(["Python", "SQL"])')]),
        req("Add education", "POST", "/api/v1/me/education/", auth="studentToken",
            body={"institution": "Savitribai Phule Pune University", "degree": "B.Tech", "field_of_study": "Computer Science",
                  "start_year": 2023, "end_year": 2027},
            tests=[status(201)]),
        req("Rejects end year before start year", "POST", "/api/v1/me/education/", auth="studentToken",
            body={"institution": "Any college", "degree": "B.Tech", "start_year": 2025, "end_year": 2020}, tests=[status(400)]),
        req("Upload a PDF resume", "POST", "/api/v1/me/resumes/", auth="studentToken",
            form=[{"key": "file", "type": "file", "src": "docs/postman/sample-resume.pdf"}],
            tests=[status(201), check("first resume is primary", "pm.expect(pm.response.json().is_primary).to.eql(true)")]),
        req("List resumes", "GET", "/api/v1/me/resumes/", auth="studentToken", tests=[status(200)]),
    ]),
    ("Recruiter listings", [
        req("Student cannot post a role", "POST", "/api/v1/jobs/", auth="studentToken", body={"title": "Not allowed"}, tests=[status(403)]),
        req("Post an internship", "POST", "/api/v1/jobs/", auth="recruiterToken",
            body={"title": "Backend Intern (API check)",
                  "description": "Temporary listing created by the Postman check. Work with Python, Django and SQL on REST endpoints.",
                  "job_type": "internship", "work_mode": "remote", "pay_min": 12000, "pay_period": "month", "duration_months": 3,
                  "skill_names": ["Python", "SQL"]},
            tests=[status(201), 'pm.collectionVariables.set("jobId", pm.response.json().id);']),
        req("My listings", "GET", "/api/v1/jobs/mine/", auth="recruiterToken", tests=[status(200)]),
        req("Edit my listing", "PATCH", "/api/v1/jobs/{{jobId}}/", auth="recruiterToken", body={"openings": 2}, tests=[status(200)]),
        req("Student cannot edit it", "PATCH", "/api/v1/jobs/{{jobId}}/", auth="studentToken", body={"title": "Hacked"}, tests=[status(403)]),
    ]),
    ("Apply and track status", [
        req("Apply", "POST", "/api/v1/jobs/{{jobId}}/apply/", auth="studentToken", body={"cover_note": "I have built two Django projects."},
            tests=[status(201), 'pm.collectionVariables.set("applicationId", pm.response.json().id);',
                   check("starts as Applied", 'pm.expect(pm.response.json().stage).to.eql("applied")')]),
        req("Cannot apply twice", "POST", "/api/v1/jobs/{{jobId}}/apply/", auth="studentToken", body={}, tests=[status(400)]),
        req("Student cannot change status", "POST", "/api/v1/applications/{{applicationId}}/status/", auth="studentToken",
            body={"stage": "selected"}, tests=[status(403)]),
        req("Recruiter shortlists", "POST", "/api/v1/applications/{{applicationId}}/status/", auth="recruiterToken",
            body={"stage": "shortlisted", "note": "Strong projects"},
            tests=[status(200), check("now Shortlisted", 'pm.expect(pm.response.json().stage).to.eql("shortlisted")')]),
        req("Status history", "GET", "/api/v1/applications/{{applicationId}}/history/", auth="studentToken",
            tests=[status(200), check("two events", "pm.expect(pm.response.json().length).to.eql(2)")]),
        req("Student is notified", "GET", "/api/v1/notifications/?unread=1", auth="studentToken",
            tests=[status(200), check("at least one unread", "pm.expect(pm.response.json().count).to.be.at.least(1)")]),
        req("Mark notifications read", "POST", "/api/v1/notifications/read-all/", auth="studentToken", tests=[status(200)]),
        req("Save the role", "POST", "/api/v1/saved-jobs/", auth="studentToken", body={"job_id": "{{jobId}}"}, tests=[status(201)]),
        req("My applications", "GET", "/api/v1/applications/", auth="studentToken", tests=[status(200)]),
        req("Withdraw", "POST", "/api/v1/applications/{{applicationId}}/withdraw/", auth="studentToken", tests=[status(200)]),
        req("Close the listing", "PATCH", "/api/v1/jobs/{{jobId}}/", auth="recruiterToken", body={"status": "closed"}, tests=[status(200)]),
    ]),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    collection = {
        "info": {
            "name": "SkillSync API",
            "_postman_id": "8f0a3c2e-5b1d-4c9e-9d1f-2a7b6c4e1f30",
            "description": "Every SkillSync REST endpoint in run order, with tests. Run it against a local server: "
                           "it creates its own example.com accounts.",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "item": [{"name": name, "item": items} for name, items in FOLDERS],
        "variable": [{"key": k, "value": ""} for k in
                     ["studentEmail", "recruiterEmail", "studentToken", "studentRefresh", "recruiterToken", "jobId", "applicationId"]]
        + [{"key": "password", "value": "Postman-check-2026!"}],
    }
    (OUT / "SkillSync.postman_collection.json").write_text(json.dumps(collection, indent=2) + "\n", encoding="utf-8")
    for name, url in (("local", "http://127.0.0.1:8000"), ("production", "https://YOUR-SERVICE.onrender.com")):
        env = {"id": f"skillsync-{name}", "name": f"SkillSync {name}", "values": [{"key": "baseUrl", "value": url, "enabled": True}]}
        (OUT / f"{name}.postman_environment.json").write_text(json.dumps(env, indent=2) + "\n", encoding="utf-8")
    (OUT / "sample-resume.pdf").write_bytes(
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%EOF\n"
    )
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
