# Deploying the BVRITH Smart Assistant to Vercel

This folder is the whole site:

- `index.html` + `corpus.json`: the chatbot page (static files)
- `api/chat.js`: one serverless function that asks Claude, using your API key

## 1. Import the project (one time)

1. Go to <https://vercel.com> and sign in with your **GitHub** account.
2. **Add New… → Project**, then **Import** `kishore262/smart-transitt`.
3. On the configure screen:
   - **Root Directory**: click *Edit* and choose `college-chatbot/web-demo`
   - **Framework Preset**: `Other`
   - **Build Command** and **Output Directory**: leave empty
4. Open **Environment Variables** and add:

   | Name | Value |
   |---|---|
   | `ANTHROPIC_API_KEY` | your key from <https://console.anthropic.com> → API Keys |

5. Click **Deploy**.

## 2. Deploy from this branch

The code is on the branch `claude/bold-ramanujan-ibeiek`, not `main`. Vercel's first deploy uses
`main`, which doesn't have this folder, so that first deploy may fail. That's expected:

1. In the project, open **Settings → Environments → Production** (older layouts: **Settings → Git**)
   and set the production **branch** to `claude/bold-ramanujan-ibeiek`.
2. Open **Deployments**, choose **Create Deployment** (or redeploy) and pick that branch.

You get a public URL like `https://smart-transitt.vercel.app`. After that, every push to the
branch redeploys automatically.

## How the AI works on the site

- The page asks `/api/chat`. The function adds the system instructions, calls Claude
  (`claude-opus-5-5`, low effort, with automatic fallback if a safety check declines) and returns the answer.
- **The API key never reaches the browser.** It lives only in Vercel's environment variables.
- **Without a key** (or if the key is wrong, the AI is busy, or a visitor asks too many questions),
  the page quietly uses its built-in search instead, and the badge shows "AI: built-in answers".
- Timetable, class-teacher, room and placement questions are always answered from the page's own
  data, without calling Claude, so they cost nothing.

## Cost and limits

Each AI answer costs roughly **US$0.02–0.03** (about ₹2) with `claude-opus-5-5`; 1,000 questions
is about US$20–30. To stay in control:

- Set a **monthly spend limit** in the Anthropic Console (Settings → Limits).
- Each visitor is limited to **20 AI questions per 10 minutes**. Change it with the env var
  `CHATBOT_RATE_LIMIT`.
- To use a different model, set `CHATBOT_MODEL` (for example `claude-haiku-5-5`, which is much
  cheaper but gives simpler answers).

After changing an environment variable, redeploy for it to take effect.

## Updating the content

Edit `template.html` or the data in `../data/`, then run `python build.py` here. It rebuilds
`index.html`, `corpus.json` and `api/prompt.js`. Commit and push, and Vercel redeploys.

## The full Flask app

The app in the parent folder (`app.py`, logins, admin panel, SQLite) is **not** suited to Vercel,
whose serverless functions keep no database between requests. Host it on a platform with a
long-running server and disk, such as Render, Railway or PythonAnywhere.
