# Deploying the BVRITH Smart Assistant to Vercel

The `web-demo/` folder is a **static site** (one `index.html` plus `corpus.json`).
It needs no server and no build step, so Vercel hosts it for free.

## What works on Vercel vs. in the Claude artifact

| | Claude artifact page | Vercel (this deploy) |
|---|---|---|
| College Q&A, timetables, placements, request emails | ✅ | ✅ |
| Answer engine | Claude writes the answers | **Built-in search** (offline). The badge shows "AI: built-in answers". |

Claude-written answers use `window.claude`, which only exists inside the Claude
app. On Vercel the page automatically falls back to its built-in search, which
still answers every question (college website, timetables, placements). To get
real AI answers on Vercel too, see "Optional: real AI answers" below.

## One-time setup

1. Go to <https://vercel.com> and sign in with your **GitHub** account.
2. Click **Add New… → Project**, then **Import** the `kishore262/smart-transitt` repo.
3. In the import screen set:
   - **Root Directory**: click *Edit* and choose `college-chatbot/web-demo`
   - **Framework Preset**: `Other`
   - **Build Command**: leave empty
   - **Output Directory**: leave empty
4. Under **Production Branch**, pick the branch that has this code.
   It is currently on `claude/bold-ramanujan-ibeiek`. (Or merge it to `main`
   first and use `main` — see below.)
5. Click **Deploy**. After about a minute you get a public URL like
   `https://smart-transitt.vercel.app`.

Every later `git push` to that branch redeploys automatically.

## Using `main` as the production branch (recommended)

Vercel's default production branch is `main`. To deploy from `main`:

```bash
git checkout main
git merge claude/bold-ramanujan-ibeiek
git push origin main
```

Then in Vercel set Production Branch to `main`.

## Optional: real AI answers on Vercel

To have Claude write the answers on the Vercel site (natural language, and
Telugu/Hindi replies), the page would call a small serverless function that
holds your Anthropic API key. This costs money per question and needs the key
stored in Vercel's environment variables. Ask and this can be added as an
`api/` function.

## The full Flask app

The app in the parent folder (`app.py`, logins, admin panel, SQLite) is **not**
suited to Vercel, which runs stateless serverless functions with no persistent
database. Host it on a platform with a long-running server and disk, such as
Render, Railway or PythonAnywhere, instead.
