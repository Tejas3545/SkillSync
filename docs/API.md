# REST API

Base path: `/api/v1/`. Interactive reference: `/api/docs/` (Swagger UI) and `/api/redoc/`. Machine-readable schema: `/api/schema/`.

## Authentication

1. `POST /api/v1/auth/register/` creates a student or recruiter account.
2. `POST /api/v1/auth/token/` with `email` and `password` returns an `access` token (valid for 30 minutes) and a `refresh` token.
3. Send `Authorization: Bearer <access>` with each request.
4. `POST /api/v1/auth/token/refresh/` returns a new access token.

Sign-in and token endpoints are rate-limited.

## Endpoints

| Method and path | Who | What |
| --- | --- | --- |
| `GET /jobs/` | anyone | Open roles. Filters: `q`, `type`, `mode`, `category`, `location`, `skill`, `origin`, `paid`, `sort` |
| `GET /jobs/{id}/` | anyone | One role |
| `POST /jobs/` | recruiter | Post a role (`skill_names` is a list of skill names) |
| `PATCH /jobs/{id}/`, `DELETE /jobs/{id}/` | owning recruiter | Edit, close (`status: closed`) or delete a role. A role that already has applicants can't be deleted |
| `GET /jobs/mine/` | recruiter | The recruiter's own roles |
| `POST /jobs/{id}/apply/` | student | Apply with the primary resume, or a chosen `resume_id` |
| `GET /applications/` | student or recruiter | A student's applications, or the applicants to a recruiter's roles |
| `POST /applications/{id}/status/` | owning recruiter | Move to `shortlisted`, `rejected`, `selected` or back to `applied`. The student is notified live |
| `POST /applications/{id}/withdraw/` | student | Withdraw |
| `GET /applications/{id}/history/` | both sides | Every status change with its time |
| `GET /notifications/`, `POST /notifications/read-all/` | signed in | Notifications. `?unread=1` filters to unread ones |
| `GET`, `POST`, `DELETE /saved-jobs/` | signed in | Saved roles |
| `GET`, `PATCH /me/` | signed in | Account |
| `GET`, `PATCH /me/profile/` | student | Headline, about, skills (`skill_names`), location, links, visibility |
| `GET`, `POST`, `PATCH`, `DELETE /me/education/` | student | Education entries |
| `GET`, `POST`, `DELETE /me/resumes/`, `POST /me/resumes/{id}/primary/` | student | PDF resumes. Upload as multipart with a `file` field: at most 5 MB each and 5 in total |
| `GET /skills/?q=`, `/categories/`, `/locations/` | anyone | Reference data |

## Live updates

A signed-in browser session connects to `ws(s)://<host>/ws/live/`. It receives a `hello` message, then a `notification` message each time something changes for that user.

## Postman

The collection and environments are in `docs/postman/`. To run them from the command line against a local server:

```bash
npx newman run docs/postman/SkillSync.postman_collection.json -e docs/postman/local.postman_environment.json
```

The run creates its own `example.com` accounts. Run it against a local or staging database, not production.
