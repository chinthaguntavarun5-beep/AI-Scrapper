# AI-Scrapper — Quick Start

A command sheet to get the app running from a fresh clone. No credentials are
required for any of this — everything below works completely free.

---

## 0. Prerequisites

| Tool | Version | Check with |
|---|---|---|
| Python | 3.11+ (built with 3.13) | `python --version` |
| Node.js | 18+ (built with 24) | `node --version` |
| npm | comes with Node | `npm --version` |
| git | any recent | `git --version` |

You'll run three things in order: **database migration** (once), then
**backend** and **frontend** each in their own terminal window, left running.

---

## 1. Get the code

```bash
git clone <repo-url> AI_Scrapper
cd AI_Scrapper
```

(If you were just handed a folder/zip instead of a git URL, skip this step —
just `cd` into the project root.)

---

## 2. Database — run once

From the **project root**:

```bash
python db/migrate.py --db backend/var/aig.db --seed
```

This creates `backend/var/aig.db`, applies all migrations, and loads the
~76-entity canonical company/alias seed list used for entity resolution.

You should see `OK: 6 migrations applied`. Re-running this command is safe —
it's idempotent and won't duplicate anything.

---

## 3. Backend — terminal #1

From the **project root**:

```bash
cd backend
python -m venv .venv
```

**Windows (PowerShell):**
```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env
.venv\Scripts\python.exe run.py
```

**macOS / Linux:**
```bash
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
cp .env.example .env
.venv/bin/python run.py
```

The Playwright install (`chromium`) is only needed for the **startups**
vertical (it drives a real browser against Y Combinator's site). Everything
else works without it.

You should see uvicorn start and bind to `http://127.0.0.1:8000`. Leave this
terminal running. Sanity check in a browser or another terminal:

```bash
curl http://127.0.0.1:8000/health
```

---

## 4. Frontend — terminal #2

From the **project root**:

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The dev server proxies `/api` and `/health`
to the backend on port 8000 automatically — no config needed.

Use a window at least **1280px wide** (a 14" laptop or bigger) — the
dashboard isn't built mobile-first.

---

## 5. Try it

On the **Dashboard** page:
1. Pick a vertical card — **Research Papers** or **Startups** are the two
   that need zero credentials and run fastest.
2. Click **Start**. Watch the log console stream live.
3. Once it finishes, go to **Explore → Research Papers** (or Startups) and
   browse the real rows — click a `source_url` to confirm it links to a real
   page (arXiv / Hugging Face / Y Combinator).
4. Check **Entities**, **Sources**, and **Quarantine** to see entity
   resolution, per-source health, and anything that got dropped.

---

## 6. Running the pipeline without the UI (optional)

Everything also runs headlessly, no web server needed at all. From
`backend/` with the venv active:

```bash
python -m src.scrapers.papers    --limit 20
python -m src.scrapers.startups  --max-scroll-rounds 8 --target-count 40
python -m src.scrapers.products  --futuretools-limit 30 --hf-spaces-limit 30
python -m src.scrapers.news
python -m src.scrapers.jobs
python -m src.run_all            # runs all five, then exports
```

Export to CSV/XLSX (always works, no credentials):

```bash
python -c "from src.storage.db import get_connection; from src.export.tabular import export_csv, export_xlsx; c=get_connection(); export_csv(c,'var/exports/csv'); export_xlsx(c,'var/exports/aig_export.xlsx')"
```

Run the test suite:

```bash
python -m pytest tests/ -q     # 91 tests
```

---

## 7. Optional: unlock more with free credentials

Nothing above needs a key. If you want the LLM extraction chain, higher
GitHub rate limits, or Google Sheets export, add keys to `backend/.env` —
see **[`TOKENS.md`](TOKENS.md)** for the full list (what each one unlocks and
where to get it free). Every credential is optional and every feature
degrades gracefully — nothing breaks, nothing is faked, if you leave `.env`
empty.

---

## Troubleshooting

- **`python` not found / wrong version** — try `python3` (macOS/Linux) or
  check `py --version` (Windows launcher).
- **Playwright browser missing** — re-run
  `python -m playwright install chromium` from inside `backend/` with the
  venv active; only needed for the startups vertical.
- **Frontend can't reach the backend** — confirm `python run.py` is still
  running in terminal #1 and bound to port 8000 (`curl http://127.0.0.1:8000/health`).
- **Port already in use** — something else is on 8000 or 5173; stop it or
  change the port (`backend/.env`'s `AIG_API_PORT`, or `vite.config.ts`'s
  `server.port`).
- **Database locked / weird errors** — make sure only one backend process is
  running against `backend/var/aig.db` at a time.

For the full architecture, requirements, and API reference, see the project
root **[`README.md`](README.md)**.
