# BVRITH Smart Assistant
**AI-Powered Intelligent College Chatbot and Student Assistance System**
for BVRIT HYDERABAD College of Engineering for Women.

A web app where students chat with an AI assistant about the college (admissions, fees, placements, hostel, buses, library and more) and about their own academics (attendance, results, timetable, deadlines and fee dues). They can also raise requests such as leave or certificates. Admins track requests, post notices, and teach the bot new answers.

## Features

| Area | What it does |
|---|---|
| **Whole-website knowledge** | `tools/crawl_site.py` reads the entire college website: every page in its sitemap, every same-site link found while crawling, and the text of linked PDF documents. It strips menus and footers and splits the text into short passages the chatbot searches. Re-run it any time to refresh. |
| **AI chatbot** | Answers college questions from hand-checked answers plus the crawled website passages. With an Anthropic API key, Claude writes natural, grounded answers (and can reply in Telugu or Hindi). Without a key it runs offline on a TF-IDF retrieval engine. |
| **Personal assistance** | "What is my attendance?", "how many classes can I skip?", "my CGPA", "today's classes", "next class", "assignments due", "pending fees", "my bus" are all answered from the student's own records. |
| **Attendance advisor** | Flags subjects below 75% and calculates how many classes are needed to recover, or how many can be missed. |
| **Request desk** | Say "raise a request for a bonafide certificate" or use the form. Requests are auto-categorised (leave, certificate, hostel, transport, fee, academic) and tracked to resolution. |
| **Dashboard** | Profile, attendance bars, today's timetable, deadlines, SGPA/CGPA, fee status, notices and requests. |
| **Admin panel** | Usage stats, request management with notes to students, unanswered or 👎-rated questions, one-click "add FAQ" (the bot learns immediately), notice publishing, and an intent breakdown. |
| **Feedback loop** | 👍/👎 on every answer; unhelpful answers appear in the admin queue. |

## Architecture

```
Browser (HTML/CSS/JS) ──► Flask (app.py) ──► ChatEngine (chatbot/engine.py)
                                               │
              1. intents.py   personal intent? ──► answer from SQLite records
              2. retriever.py TF-IDF search over knowledge_base.json + admin FAQs
                              + site_corpus.json (whole website, crawled)
              3. llm.py       Claude (grounded on top passages + student snapshot)
                              └─ no key / API error ─► best KB answer or "noted for admin"
```

- `data/knowledge_base.json`: 27 hand-checked entries with a source URL each, collected from the college website on 2026-12-08. These answer the most common questions and win when they match well.
- `data/site_corpus.json`: passages from the whole website, built by `tools/crawl_site.py`. These answer everything else, each with a link to its page.
- `db.py`: SQLite schema and demo seed data (students, subjects, attendance, marks, timetable, assignments, fees, notices, tickets, chat log, FAQs).
- Claude model: `claude-opus-5-5` at low effort (fast and cheap for chat), with a cached system prompt and server-side refusal fallback. Override the model with `CHATBOT_MODEL`.

## Run it

```bash
cd college-chatbot
```

```bash
pip install -r requirements.txt
```

```bash
python app.py
```

Open http://127.0.0.1:5000 and sign in:

| Role | Username | Password |
|---|---|---|
| Student | `23WH1A0501` (or `23WH1A0502`) | `student123` |
| Admin | `admin` | `admin123` |

**To enable Claude answers:** run `ant auth login` (or set `ANTHROPIC_API_KEY`) before starting the app. The header badge shows `AI: Claude` when it is active and `AI: offline mode` otherwise.

Optional environment variables: `SECRET_KEY` (set this in production), `CHATBOT_DB` (database path, default `instance/college.db`), `PORT`, `CHATBOT_MODEL`, `CHATBOT_DISABLE_LLM=1`.

## Refresh the website knowledge

```bash
python tools/crawl_site.py
```

This obeys robots.txt and waits between requests; the full site takes about 15 to 30 minutes. Use `--no-pdf` to skip PDF documents, or `--max-pages 50` for a quick trial. Restart the app afterwards. To refresh the Claude page too, run `python web-demo/build.py` and republish `web-demo/index.html` with `web-demo/corpus.json`.

## Tests

```bash
python -m pytest -q
```

The tests cover retrieval accuracy on 14 real questions, intent detection, the attendance maths, tickets, admin FAQ learning, the HTTP API, access control, and the Claude grounding path (using a fake model, so no API calls are made).

## Going to production

- Replace the demo seed in `db.py` with an import from the college ERP or exam-cell data, and change the demo passwords.
- Re-check `data/knowledge_base.json` against the website each semester. Fees, intake and placement figures change.
- Run behind a production WSGI server (e.g. `gunicorn "app:create_app()"`) with HTTPS and a fixed `SECRET_KEY`.
