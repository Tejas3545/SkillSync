# Third-party notices

SkillSync's own code, text and design are original to this project. It uses the following open-source components and data sources.

## Bundled in the page

| Component | Licence | Where |
| --- | --- | --- |
| Geist typeface, Vercel | SIL Open Font License 1.1 | `static/fonts/` with `OFL.txt` |
| Lucide icons | ISC | `templates/partials/icons.html`, licence in `static/icons/` |
| SortableJS | MIT | `static/vendor/` with its licence |

On Apple devices the interface uses the system font (SF Pro) through the `-apple-system` font stack; the font itself is not shipped.

## Python packages

Django, Django REST Framework, Channels, Daphne, drf-spectacular, django-filter, dj-database-url and SimpleJWT are BSD-licensed. WhiteNoise, nh3, channels-redis and python-dotenv are MIT or BSD. psycopg is LGPL-3.0 (used as an unmodified library). requests is Apache-2.0. The full list with versions is in `requirements.txt`.

## Listing data

| Source | How it is used |
| --- | --- |
| [Himalayas](https://himalayas.app) public jobs API | Read through the official API. Every listing names Himalayas as its source and sends applicants to the original posting. |
| [Remotive](https://remotive.com) public jobs API | Read through the official API at most four times a day, as Remotive asks. Every listing names Remotive as its source and links to the original posting. |

Listings stay the property of the companies that posted them. SkillSync does not scrape any website and does not invent listings, companies or people.

## Reference data

The skills, job categories and Indian cities in `apps/taxonomy/data/taxonomy.json` were compiled for this project from common, factual names.
