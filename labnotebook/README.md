# ELN – Polyglycidol Lab Notebook

Web-based Electronic Lab Notebook for polyglycidol polymerization experiments.  
Built with FastAPI (Python) + SQLite + vanilla JS.

---

## Features

- 🔐 **User accounts** — each group member logs in with their own credentials
- 🧪 **Experiment records** — full notebook page per experiment with auto-calculations
- ⚗️ **Reagent table** — mass auto-calculated from Mw × mmol
- 📐 **Auto-calculations** — Mn teórico, Đ (Mw/Mn), Mn_theo/Mn_exp updated in real time
- 📎 **GPC file upload** — attach ASTRA reports; values auto-parsed when possible
- 📊 **Comparative charts** — Đ by experiment, Mn theo vs exp, Đ by solvent/base
- 📦 **Reagent inventory** — lab stock tracker with locations
- ⬇️ **CSV export** — download all experiments as spreadsheet
- 🖨️ **PDF export** — print any experiment as a PDF report

---

## Project Structure

```
labnotebook/
├── main.py              ← FastAPI backend (all API endpoints)
├── requirements.txt     ← Python dependencies
├── railway.toml         ← Railway deployment config
├── Procfile             ← Render deployment config
├── lab.db               ← SQLite database (auto-created on first run)
├── uploads/             ← Uploaded GPC files
└── static/
    └── index.html       ← Full frontend (single file)
```

---

## Option A: Deploy on Railway (recommended, free)

Railway gives you a free persistent server. Takes ~10 minutes.

### Step 1 — Push to GitHub

```bash
# Create a GitHub repository (github.com → New repository)
cd labnotebook
git init
git add .
git commit -m "Initial ELN"
git remote add origin https://github.com/YOUR_USER/labnotebook.git
git push -u origin main
```

### Step 2 — Deploy on Railway

1. Go to **railway.app** and sign in with GitHub
2. Click **"New Project" → "Deploy from GitHub repo"**
3. Select your `labnotebook` repository
4. Railway auto-detects Python and deploys ✓
5. Click **"Generate Domain"** to get your public URL (e.g. `labnotebook.up.railway.app`)

### Step 3 — Add a persistent volume (so your database survives redeploys)

1. In Railway project → click your service → **"Volumes"**
2. Add volume, mount path: `/app`
3. Redeploy

That's it! Share the URL with your group.

---

## Option B: Deploy on Render (also free)

1. Push to GitHub (same as Step 1 above)
2. Go to **render.com** → New → **Web Service**
3. Connect your GitHub repo
4. Settings:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add a **Disk** (Storage tab) mounted at `/app/uploads` to persist files
6. Deploy

---

## Option C: Run locally (for testing)

```bash
# Install Python 3.11+ if needed
cd labnotebook
pip install -r requirements.txt
python main.py
# Open http://localhost:8000
```

---

## First Login

Default credentials (change immediately!):
- **Username:** `admin`
- **Password:** `labgroup2026`

To change the admin password: log in → use the Register tab to create your real account,  
then ask Claude to add a "change password" endpoint, or edit `lab.db` directly with DB Browser for SQLite.

---

## Adding Group Members

Each person registers their own account at the login screen.  
There are no roles — everyone sees and can edit all experiments.

---

## Backup

Your data is in `lab.db` (SQLite file) and `uploads/` folder.  
To back up: download these two and keep them safe.

On Railway/Render with a volume, the data persists across deploys automatically.

---

## Customization

All the chemistry-specific logic is in `static/index.html` (frontend) and `main.py` (backend).  
Both are heavily commented and easy to modify. Common customizations:

- **Add new fields** to the form: add to the SQL schema in `init_db()`, add to the form HTML, add to the `saveExp()` payload
- **Change auto-complete suggestions**: edit the `<datalist id="dReagents">` in `index.html`
- **Add new charts**: add a `<canvas>` element and a new `Chart()` call in `loadCharts()`

---

## Tech Stack

| Layer    | Technology |
|----------|-----------|
| Backend  | FastAPI (Python) |
| Database | SQLite (single file, zero config) |
| Frontend | Vanilla JS + Chart.js |
| Fonts    | IBM Plex Mono + IBM Plex Sans |
| Hosting  | Railway or Render (free tier) |

---

Built with Claude · Anthropic
