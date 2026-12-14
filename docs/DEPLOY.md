# Deploying SkillSync for free

**Recommended:** Render for the app and Supabase for PostgreSQL. Both have free plans.

**Why not Netlify or Cloudflare Pages?** They host static files and short-lived functions. SkillSync is a long-running Python server that keeps WebSocket connections open and talks to PostgreSQL, which those platforms can't run.

## Free-plan limits

- **Render free web service:** it sleeps after 15 minutes without visitors, and the first visit after that takes about a minute to wake it. Live updates work while it is awake.
- **Supabase free plan:** 500 MB of database storage, which is plenty for this app. The project pauses after a week without activity; unpause it in the Supabase dashboard.
- **GitHub Actions:** the scheduled feed refresh runs on the free minutes that public and private repositories get.

## 1. Database on Supabase

1. Sign up at https://supabase.com (free plan).
2. Create a project, pick a region close to your Render region (for example Singapore).
3. Click **Connect**, choose **Session pooler**, and copy the URI. It looks like `postgres://postgres.<project-ref>:<password>@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require`. Use port 5432 (session pooler). The transaction pooler on port 6543 does not work with Django's prepared statements.
4. If the password has special characters, URL-encode them.

## 2. App on Render

1. Push this repository to GitHub.
2. Sign up at https://render.com, choose **New > Blueprint**, and select the repository. Render reads `render.yaml`.
3. When asked, fill in:
   - `DATABASE_URL`: the Supabase connection string.
   - `ADMIN_URL`: a path that is hard to guess, such as `staff-7f3k2/`.
   
   Render generates `SECRET_KEY` and `CRON_TOKEN` itself.
4. Deploy. The build installs packages, collects static files, runs migrations and loads the reference data. The app is then served at `https://<name>.onrender.com`.
5. Create your admin account. In the Render dashboard, open **Shell** and run:
   `python manage.py createsuperuser`
6. Load the first listings, from the same Shell:
   `python manage.py import_jobs`

## 3. Scheduled listing refresh (GitHub Actions)

The workflow `.github/workflows/refresh-feeds.yml` calls the site every six hours to pull fresh listings.

In GitHub, go to **Settings > Secrets and variables > Actions** and add two secrets:

- `SITE_URL`: for example `https://skillsync.onrender.com`, with no trailing slash.
- `CRON_TOKEN`: copy the value from the Render service's **Environment** tab.

To test it right away, open **Actions > Refresh partner listings > Run workflow**.

## Optional: Redis

The app runs without Redis. Cache and live updates then work inside the single server process, which is exactly what the free plan gives you.

If you later run more than one instance, create a free Render Key Value instance and set `REDIS_URL` to its internal URL.

## Optional: email

Password-reset emails print to the server log until you set `EMAIL_HOST`, `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD`. Any SMTP provider with a free tier works.
