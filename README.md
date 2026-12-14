# SkillSync

A job and internship platform for students, recruiters and administrators. Students build one profile, apply in a click and watch each application move from Applied to Shortlisted to Selected or Rejected as it happens. Recruiters post roles and move candidates through a drag-and-drop pipeline. Administrators moderate listings, verify companies and watch the partner feeds.

Built for the Weintern internship programme, Track 2.

## What it does

| Area | Features |
| --- | --- |
| Students | Profile with headline, skills, education and up to five PDF resumes; skill-match score on every role; one-click apply; live status timeline; withdraw; saved roles; tracking for applications made on other sites; deadlines as a calendar file; data export and account deletion |
| Recruiters | Company profile (verified automatically when the sign-up email matches the company website's domain); post, edit, close and delete roles; dashboard with response rate; drag-and-drop pipeline that notifies candidates instantly; candidate pages with resume and private notes |
| Administrators | Console with 14-day activity, people, company verification, listing moderation, a reports queue and partner feed controls |
| Search | PostgreSQL full-text search over title, skills, company and description, with filters for type, work mode, category, location, skill, pay and source |
| Real time | WebSockets (Django Channels) push status changes and notifications to open pages; a 20-second polling fallback covers blocked connections |
| Caching | Listing pages, facets, home-page figures and API reads are cached; cache keys carry a version that is bumped whenever a job changes, so nothing stale is served |
| Listings | Recruiter posts, plus real listings from the free official APIs of [Himalayas](https://himalayas.app) and [Remotive](https://remotive.com), credited and linked to the original posting. No scraping and no invented data |
| REST API | JWT auth, every main action, OpenAPI schema, Swagger UI at `/api/docs/`, ReDoc at `/api/redoc/`, and a tested Postman collection |

## Stack

Python 3.11, Django 5.2 LTS, Django REST Framework, SimpleJWT, drf-spectacular, Django Channels with Daphne, PostgreSQL 16, optional Redis, WhiteNoise. The interface is hand-written HTML, CSS and plain JavaScript with no front-end framework.

## Run it locally

You need Python 3.11. PostgreSQL does not need to be installed: in development the app starts an embedded PostgreSQL 16 in `.pgdata/`.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
python manage.py migrate
python manage.py load_taxonomy    # skills, categories and Indian cities
python manage.py import_jobs      # real listings from the partner APIs
python manage.py createsuperuser  # your admin account
python manage.py runserver
```

Open http://127.0.0.1:8000. The staff console is at `/console/`.

## Checks

| Check | Command | What it covers |
| --- | --- | --- |
| Test suite | `python manage.py test tests` | Permissions per role, apply and status flow, withdraw, resume access, uploads, search, feed importers, the REST API and the WebSocket push |
| Browser check | `python scripts/browser_qa.py` (server running) | Every page as visitor, student, recruiter and admin at desktop and phone sizes; fails on any JavaScript error, server error or sideways scrolling; proves a status change reaches an open page without reload |
| API collection | `npx newman run docs/postman/SkillSync.postman_collection.json -e docs/postman/local.postman_environment.json` (server running) | 37 requests and 66 assertions, from sign-up to withdrawal |
| Deploy checks | `python manage.py check --deploy` with `DEBUG=false` | Production security settings |

GitHub Actions runs lint, migration, deploy checks and the test suite against PostgreSQL 16 on every push.

## Deploy for free

Render (web service) and Supabase (PostgreSQL), both on their free plans. Step by step in [docs/DEPLOY.md](docs/DEPLOY.md).

## Branches

- `main`: what is deployed
- `develop`: integration
- `feature/*`: one branch per feature, merged into `develop` by pull request

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how the parts fit together
- [docs/API.md](docs/API.md): REST API overview
- [docs/DEPLOY.md](docs/DEPLOY.md): free hosting
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md): licences and data sources
