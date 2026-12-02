# Architecture

```
Browser (HTML + CSS + plain JS)          API clients (Postman, apps)
   |  HTTP             |  WebSocket /ws/live/         |  HTTP + JWT
   v                   v                              v
+-------------------------------------------------------------------+
| Daphne (ASGI)                                                     |
|  Django views (pages)   Channels LiveConsumer   DRF API /api/v1/  |
|            \                  ^                      /            |
|             +--> services: apply_to_job, change_stage, withdraw   |
|                       |  notify() -> on commit -> group_send      |
+-----------------------|-------------------------------------------+
                        v
   PostgreSQL 16 (data, full-text search, resumes)   Cache + channel layer
                                                     (Redis, or in-process)
                        ^
   Partner APIs (Himalayas, Remotive) <- import_jobs <- GitHub Actions cron
```

## Apps

| App | Responsibility |
| --- | --- |
| `accounts` | Users (email sign-in, role), student profiles, education, resumes (stored in PostgreSQL, served only through a permission check), companies and recruiter profiles |
| `taxonomy` | Skills, categories, locations |
| `jobs` | Listings (native and partner), search vector, saved roles, the public listing pages |
| `applications` | Applications, status history, the student and recruiter dashboards, the pipeline board, and the service layer that enforces the rules |
| `notifications` | Stored notifications, the WebSocket consumer, the inbox |
| `feeds` | Partner importers, run history, the cron endpoint |
| `moderation` | Reports about listings |
| `console` | Staff console |
| `api` | REST API: serializers, permissions, viewsets |
| `core` | Cache helpers, security headers, decorators, template tags, home and static pages |

## Key decisions

**One set of rules for pages and API.** Applying, changing status and withdrawing all go through `apps/applications/services.py`, so the web pages and the API cannot drift apart. Each status change locks the row (`select_for_update`), writes an `ApplicationEvent`, stores a `Notification`, and only after the transaction commits pushes the event to the student's WebSocket group.

**Live updates that degrade gracefully.** A page opens one WebSocket. When an event arrives, the page refreshes only the parts that changed: badges, timelines and counts. If the socket can't connect, the page asks `/notifications/unread.json` every 20 seconds instead.

**Caching without stale pages.** Listing IDs, facet counts, home-page figures and API reads are cached under keys that include a version number. Saving or deleting a job, or changing its skills, bumps the version on commit, so the next request rebuilds the entry. Redis is used when `REDIS_URL` is set; otherwise an in-process cache is used.

**Search.** Each job stores a weighted `SearchVector`: title, then skills and company, then description. A GIN index serves it. Queries use web-search syntax ("quoted phrases", -exclusions), a case-insensitive title and company match catches partial words, and trigram similarity is added when the `pg_trgm` extension is available.

**Partner listings.** The importers call only official, free JSON APIs. They:

- clean the HTML with `nh3`
- strip emojis from titles
- map pay periods and locations
- detect skills from a curated list
- keep India-friendly remote roles

Each listing is upserted by `(source, external_id)`. Listings that stop appearing are closed. Remotive is fetched at most every six hours, because Remotive asks for no more than four fetches a day.

**Security.**

- CSP with `script-src 'self'`: no inline scripts or handlers.
- CSRF on every form.
- Logout only by POST.
- Redirects checked against the site's own host.
- Login attempts throttled per IP and email.
- Uploads must be PDFs (checked by magic bytes) of at most 5 MB.
- A resume can be opened only by its owner, staff, or recruiters the student applied to (or, if the student chooses, verified recruiters). Each view is logged.
- The data admin lives at a configurable path.
