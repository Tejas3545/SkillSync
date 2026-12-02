"""End-to-end browser check against a running server (default http://127.0.0.1:8000).

Walks every page as a visitor, student, recruiter and admin on desktop and phone sizes,
fails on any JavaScript error, failed request or server error, and proves the live status
update reaches a student's open page without a reload. Accounts it creates use the
reserved example.com domain and are deleted at the end.

    python scripts/browser_qa.py [base_url]
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# The script itself only creates and deletes its own accounts; Playwright's loop runs alongside.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

import asyncio  # noqa: E402

import django  # noqa: E402

django.setup()
if sys.platform == "win32":
    # Daphne/Twisted switch Windows to the selector loop, which can't start Playwright's browser process.
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from playwright.sync_api import expect, sync_playwright  # noqa: E402

from apps.accounts.models import Company, User  # noqa: E402

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
OUT = ROOT / "test-artifacts"
OUT.mkdir(exist_ok=True)
PASSWORD = "Qa-check-Pass-2026!"
STUDENT = "qa-student@example.com"
RECRUITER = "qa-recruiter@example.com"
ADMIN = "qa-admin@example.com"
errors: list[str] = []


def cleanup():
    users = User.objects.filter(email__in=[STUDENT, RECRUITER, ADMIN])
    company_ids = list(users.filter(recruiter_profile__isnull=False).values_list("recruiter_profile__company_id", flat=True))
    users.delete()
    Company.objects.filter(pk__in=company_ids, recruiters__isnull=True).delete()


def watch(page, label):
    page.on("pageerror", lambda exc: errors.append(f"[{label}] JS error: {exc}"))
    def on_console(msg):
        # 404 resource messages are reported with their URL by on_response below.
        if msg.type == "error" and "status of 404" not in msg.text:
            errors.append(f"[{label}] console: {msg.text}")

    page.on("console", on_console)

    def on_response(resp):
        if resp.status >= 500 or (resp.status == 404 and "/does-not-exist/" not in resp.url):
            errors.append(f"[{label}] HTTP {resp.status} {resp.url}")

    page.on("response", on_response)
    page.on("requestfailed", lambda req: "/ws/" not in req.url and errors.append(f"[{label}] failed: {req.url} {req.failure}"))


def visit(page, path, label, shot=None):
    resp = page.goto(BASE + path, wait_until="networkidle")
    if resp is None or resp.status >= 400:
        errors.append(f"[{label}] {path} returned {resp.status if resp else 'nothing'}")
    page.wait_for_timeout(300)
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    if overflow > 2:
        errors.append(f"[{label}] {path} scrolls sideways by {overflow}px")
    if shot:
        page.screenshot(path=str(OUT / f"{shot}.png"), full_page=False)


def register(page, role, email, name, company=None):
    page.goto(BASE + f"/account/register/?role={role}", wait_until="networkidle")
    page.check(f"input[name=role][value={role}]")
    page.fill("#id_full_name", name)
    page.fill("#id_email", email)
    page.fill("#id_password", PASSWORD)
    if company:
        page.fill("#id_company_name", company)
        page.fill("#id_company_website", "https://example.com")
    page.check("#id_is_adult")
    page.check("#id_accept_terms")
    page.click("main button:has-text('Create account')")
    page.wait_for_load_state("networkidle")


def main():
    cleanup()
    pdf = Path(tempfile.gettempdir()) / "qa-resume.pdf"
    pdf.write_bytes(b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for size, viewport in (("desktop", {"width": 1366, "height": 860}), ("phone", {"width": 390, "height": 844})):
            ctx = browser.new_context(viewport=viewport)
            page = ctx.new_page()
            watch(page, f"visitor/{size}")
            for path, shot in (("/", "home"), ("/jobs/", "jobs"), ("/jobs/?type=internship&q=python", None),
                               ("/account/login/", "login"), ("/account/register/", "register"), ("/about/data/", None),
                               ("/privacy/", None), ("/terms/", None), ("/does-not-exist/", None)):
                if path == "/does-not-exist/":
                    page.goto(BASE + path)
                    continue
                visit(page, path, f"visitor/{size}", f"{size}-{shot}" if shot else None)
            # open the first job and filter interactively
            page.goto(BASE + "/jobs/", wait_until="networkidle")
            if size == "desktop":
                page.click("#filters input[name=type][value=internship] + span")
                page.wait_for_timeout(900)
                if "type=internship" not in page.url:
                    errors.append("[visitor] filter did not update the URL")
            first = page.locator(".job-row h3 a").first
            if first.count():
                first.click()
                page.wait_for_load_state("networkidle")
                page.screenshot(path=str(OUT / f"{size}-job-detail.png"))
            ctx.close()

        # Recruiter posts a role
        rctx = browser.new_context(viewport={"width": 1366, "height": 860})
        rpage = rctx.new_page()
        watch(rpage, "recruiter")
        register(rpage, "recruiter", RECRUITER, "QA Recruiter", company="QA Check Company")
        rpage.goto(BASE + "/jobs/new/", wait_until="networkidle")
        rpage.fill("#id_title", "QA Check Internship")
        rpage.select_option("#id_job_type", "internship")
        rpage.select_option("#id_category", index=1)
        rpage.select_option("#id_work_mode", "remote")
        rpage.fill("#id_skills_input", "Python, SQL")
        rpage.fill("#id_pay_min", "10000")
        rpage.fill("#id_duration_months", "3")
        rpage.fill("#id_description", "Temporary listing created by the automated browser check. It is deleted when the check finishes.")
        rpage.click("main button:has-text('Publish listing')")
        rpage.wait_for_load_state("networkidle")
        if "/applications/pipeline/" not in rpage.url:
            errors.append(f"[recruiter] posting failed, at {rpage.url}")
        pipeline_url = rpage.url
        job_url = rpage.locator("a:has-text('View listing')").get_attribute("href")
        for path in ("/applications/recruiter/", "/account/company/", "/notifications/"):
            visit(rpage, path, "recruiter")

        # Student builds a profile and applies
        sctx = browser.new_context(viewport={"width": 390, "height": 844})
        spage = sctx.new_page()
        watch(spage, "student")
        register(spage, "student", STUDENT, "QA Student")
        spage.fill("#id_headline", "Automated check")
        spage.fill("#id_skills_input", "Python, Git")
        spage.click("main button:has-text('Save profile')")
        spage.wait_for_load_state("networkidle")
        spage.set_input_files("input[type=file]", str(pdf))
        spage.check("#id_consent")
        spage.click("#resumes button[type=submit]:has-text('Upload')")
        spage.wait_for_load_state("networkidle")
        spage.goto(BASE + job_url, wait_until="networkidle")
        spage.screenshot(path=str(OUT / "phone-job-apply.png"), full_page=True)
        spage.click("button:has-text('Apply now')")
        spage.wait_for_load_state("networkidle")
        for path in ("/applications/student/", "/account/profile/", "/jobs/saved/", "/notifications/", "/account/settings/"):
            visit(spage, path, "student", "phone-student-dashboard" if path == "/applications/student/" else None)
        spage.goto(BASE + "/applications/mine/", wait_until="networkidle")
        spage.wait_for_function("document.querySelector('[data-live-status]').textContent === 'Live'", timeout=10000)

        # Recruiter moves the candidate; the student's open page must update without reload
        rpage.goto(pipeline_url, wait_until="networkidle")
        rpage.screenshot(path=str(OUT / "desktop-pipeline.png"))
        rpage.select_option(".card select[data-move]", "shortlisted")
        badge = spage.locator("[data-stage-badge]").first
        try:
            expect(badge).to_have_text("Shortlisted", timeout=8000)
        except AssertionError:
            errors.append("[live] student badge did not update to Shortlisted without reload")
        spage.wait_for_timeout(1500)
        opacity = spage.evaluate("getComputedStyle(document.querySelector('.app-card')).opacity")
        if float(opacity) < 0.99:
            errors.append(f"[live] application card left invisible after live refresh (opacity {opacity})")
        spage.screenshot(path=str(OUT / "phone-live-update.png"))
        rpage.goto(BASE + "/applications/recruiter/", wait_until="networkidle")
        rpage.locator(".table a").first.click()
        rpage.wait_for_load_state("networkidle")

        # Admin console
        User.objects.create_superuser(email=ADMIN, password=PASSWORD)
        actx = browser.new_context(viewport={"width": 1366, "height": 860})
        apage = actx.new_page()
        watch(apage, "admin")
        apage.goto(BASE + "/account/login/", wait_until="networkidle")
        apage.fill("#id_username", ADMIN)
        apage.fill("#id_password", PASSWORD)
        apage.click("main button:has-text('Sign in')")
        apage.wait_for_load_state("networkidle")
        for path in ("/console/", "/console/users/", "/console/companies/", "/console/jobs/", "/console/reports/", "/console/feeds/"):
            visit(apage, path, "admin", "desktop-console" if path == "/console/" else None)
        browser.close()
    cleanup()
    if errors:
        print("FAILED")
        for e in errors:
            print(" -", e)
        sys.exit(1)
    print("Browser check passed: no JavaScript errors, no server errors, no sideways scrolling, live update works.")


if __name__ == "__main__":
    try:
        main()
    finally:
        cleanup()
