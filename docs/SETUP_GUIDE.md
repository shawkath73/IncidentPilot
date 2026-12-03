# Beginner setup guide: from zip file to live website

Follow the parts in order. Do not skip the "You should see" checks; they tell you whether to continue.
Total time: about 60-90 minutes. Total cost: Rs 0 on the free tiers.
Button names on websites change sometimes. If yours differ slightly, look for the closest match.

## The accounts you need

| Account | What it is for | You may already have it |
| --- | --- | --- |
| GitHub | Stores your code | Yes (shawkath73) |
| Google AI Studio | Gives you a Gemini API key | Probably, from your Code Agent |
| Neon | Free Postgres database with vector search (pgvector) | No, create in Part 4 |
| Render | Runs your app on the internet | Yes if you deployed Code Agent, else create in Part 5 |

**Golden rule: an API key or database URL is a password.** Never paste it into chat, a GitHub file, a
comment, a screenshot or an email. Only paste it into the "Environment variables" boxes described below.

---

## Part 1: Run it on your own computer first

1. Unzip `incident-pilot.zip`. Move the `incident-pilot` folder somewhere easy, such as `Documents`.
2. Open **VS Code**, choose **File > Open Folder**, and pick `incident-pilot`.
3. Open the terminal: **Terminal > New Terminal**. It should show PowerShell.
4. Check Python: type `python --version` and press Enter. You need 3.11 or newer.
5. Create a private Python environment (this keeps the project's packages separate):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   If you see a red error about "running scripts is disabled", run this once and try again:
   `Set-ExecutionPolicy -Scope Process Bypass`
   You should see `(.venv)` at the start of the line.
6. Install the packages (takes a few minutes):
   ```powershell
   pip install -r requirements-dev.txt
   ```
7. Run the tests:
   ```powershell
   pytest -q
   ```
   **You should see:** `30 passed`. The first run can take 20-60 seconds. If anything fails, stop and send
   me the last 20 lines of the output.
8. Start the app:
   ```powershell
   uvicorn app.main:app --reload
   ```
9. Open a browser at **http://127.0.0.1:8000**.

**You should see:** the IncidentPilot page with a yellow "Demo mode" banner and a table of findings. Click
**Plan fix** on any row, then **Approve & apply**. The status should change to `resolved` and the row should
disappear after refresh. Click **Reset sandbox** to bring the problems back.
Stop the app with **Ctrl+C**.

Demo mode is normal at this stage: you have not given it a Gemini key yet.

---

## Part 2: Put the code on GitHub

1. Go to https://github.com and sign in.
2. Click the **+** at the top right, then **New repository**.
3. Repository name: `incident-pilot`. Choose **Public**.
4. **Do not** tick "Add a README", ".gitignore" or "license" (the project already has them).
5. Click **Create repository**. GitHub shows a page with commands; keep it open.
6. In the VS Code terminal (stop the app first with Ctrl+C), run these one at a time:
   ```powershell
   git init
   git add .
   git commit -m "Initial commit: IncidentPilot"
   git branch -M main
   git remote add origin https://github.com/shawkath73/incident-pilot.git
   git push -u origin main
   ```
   If a window asks you to sign in to GitHub, follow it.
7. Refresh the GitHub page. **You should see** your files and the README with its diagram.
8. Check that no secret is in the repo: there should be **no** `.env` file listed.

---

## Part 3: Your Gemini API key

1. Go to https://aistudio.google.com and sign in with your Google account.
2. Click **Get API key**, then **Create API key** (choose a project if asked).
3. Copy the key and paste it into a private note on your computer (not a file inside the project).
4. Find the model name your Code Agent uses: it is the `GEMINI_MODEL` value in your Code Agent's Render
   settings. If you cannot find it, leave the default `gemini-2.5-flash`; if the app later shows a model
   error, change this value to a model name listed in AI Studio.
5. Test it locally. In the VS Code terminal (with `(.venv)` showing):
   ```powershell
   $env:GEMINI_API_KEY = "paste-your-key-here"
   $env:GEMINI_MODEL = "gemini-2.5-flash"
   uvicorn app.main:app --reload
   ```
6. Open http://127.0.0.1:8000.

**You should see:** the yellow banner is gone, and the badges say `planner: gemini` and an embedder starting
with `gemini-embedding`. Click **Plan fix** on a row. The plan should show a reason written by the model and a
list of sources. If it says `plan_failed` with a "Planner error", the key or model name is wrong.

Now measure it (this is the evidence for your resume; it uses a few API calls):
```powershell
python -m evaluation.run_eval
```
Open `results/eval.json`. Keep it. Quote only what it says.

Stop the app with Ctrl+C. Close the terminal when finished, which also clears the key from your session.

---

## Part 4: Neon database (the vector database)

1. Go to https://neon.com and click **Sign up**. Signing in with GitHub is the easiest.
2. Create a project: click **New Project**, name it `incident-pilot`, choose the region closest to you
   (for example Singapore), and click **Create**.
3. Open the **SQL Editor** from the left menu, paste this, and click **Run**:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
   **You should see:** a success message. This turns on vector search.
4. Click **Connect** (or "Connection details"). You will see a connection string that starts with
   `postgresql://`. If there is a **Connection pooling** switch, turn it **off** so the string has no
   `-pooler` in it. Copy it to your private note. It ends with `sslmode=require`; keep that part.
5. Test it locally (keep your Gemini variables too):
   ```powershell
   $env:GEMINI_API_KEY = "paste-your-key-here"
   $env:GEMINI_MODEL = "gemini-2.5-flash"
   $env:DATABASE_URL = "paste-your-neon-string-here"
   uvicorn app.main:app --reload
   ```
6. Open http://127.0.0.1:8000. **You should see** the badge `store: pgvector`.
7. Back in the Neon SQL Editor, run:
   ```sql
   SELECT count(*) FROM runbook_docs_768;
   ```
   **You should see:** `25`. That means your runbooks are stored as vectors in Postgres.

---

## Part 5: Render (put it on the internet)

1. Go to https://render.com and sign up with GitHub.
2. Click **New +**, then **Web Service**.
3. Choose to build from a **Git provider**, connect GitHub if asked, allow access to your repositories, and
   select `incident-pilot`. Click **Connect**.
4. Fill in the form:

   | Field | Value |
   | --- | --- |
   | Name | `incident-pilot` (this becomes part of your URL) |
   | Region | Singapore (closest to India) |
   | Branch | `main` |
   | Language / Runtime | **Docker** |
   | Instance Type | **Free** |

5. Scroll to **Environment Variables** and add these four (click **Add Environment Variable** for each):

   | Key | Value |
   | --- | --- |
   | `GEMINI_API_KEY` | your key from Part 3 |
   | `GEMINI_MODEL` | the model name from Part 3 |
   | `DATABASE_URL` | your Neon string from Part 4 |
   | `MAX_MODEL_CALLS_PER_HOUR` | `60` |

6. Open **Advanced** and set **Health Check Path** to `/api/health`.
7. Click **Create Web Service**. Render builds a Docker image. Watch the **Logs**; the first build takes
   about 3-8 minutes.
   (The `render.yaml` file in the repo is only used for "Blueprint" deployments. Because you created this
   service by hand, you type the settings yourself, as above.)

**You should see:** the logs end with a line saying the service is live, and a URL like
`https://incident-pilot-xxxx.onrender.com` near the top of the page.

---

## Part 6: Check the live site

1. Open your Render URL. The first load can take 30-60 seconds because free services sleep after
   15 minutes without visitors. This is normal.
2. **You should see:** no yellow banner; badges `planner: gemini`, `store: pgvector`.
3. Click **Plan fix** on `acme-public-assets` (the public bucket). With a real model reading the retrieved
   policy, the plan should be `escalate_to_human`. Other findings should get the matching fix tool.
4. Click **Approve & apply** on a planned fix. The status should become `resolved`.
5. Check the **Audit log** at the bottom shows planned, approved and verified events.
6. Visit `https://YOUR-URL/api/health`. It should show `"status":"ok"`.

If the public-bucket plan is **not** `escalate_to_human`, that is a real result, not a bug in the guide: the
model ignored the policy. Tell me, and keep the screenshot; it is useful to discuss in an interview.

---

## Part 7: Finish the project page

1. Open `README.md`, replace `_add your URL_` with your Render URL.
2. Save a screenshot of the live site as `docs/screenshot.png` and add `![screenshot](docs/screenshot.png)`
   under the title.
3. Add your real evaluation numbers to the README (a small table copied from `results/eval.json`).
4. Commit and push:
   ```powershell
   git add .
   git commit -m "Add live URL, screenshot and evaluation results"
   git push
   ```
   Render redeploys automatically.

---

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `pytest` fails on first run | Re-run once. Still failing: send me the last 20 lines. |
| Render build fails | Open the build log, copy the last 30 lines, send them to me. |
| Site shows "Could not reach the API" | The free service is waking up. Wait 60 seconds and refresh. |
| `plan_failed` with "Planner error" | Wrong or missing `GEMINI_API_KEY`, or a model name your account does not have. |
| Retrieval error in the plan box | Check `DATABASE_URL` is the full string including `sslmode=require`. |
| "Demo rate limit reached" | You hit `MAX_MODEL_CALLS_PER_HOUR`. Wait, or raise it in Render > Environment. |
| Render says out of memory | Rare; it uses about 240 MB. Send me the log. |
| You pasted a key somewhere public | Delete that key in AI Studio and create a new one right away. |

## Before you add this to your resume

Only claim what you finished and verified: deployed on Render, Postgres with pgvector on Neon, retrieval
evaluated with the numbers you measured, simulated AWS (moto). Do not claim real AWS, LangChain, LangGraph or MCP.
