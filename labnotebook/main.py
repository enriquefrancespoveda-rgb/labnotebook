"""
ELN – Polyglycidol Lab Notebook
Backend: FastAPI + SQLite
"""

from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Form, Request, status
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import sqlite3, hashlib, secrets, json, os, shutil, re
from datetime import datetime
from pathlib import Path
from typing import Optional
import uvicorn

# ── CONFIG ─────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).parent
DB_PATH    = BASE_DIR / "lab.db"
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = FastAPI(title="ELN – Lab Notebook")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/static",  StaticFiles(directory=BASE_DIR / "static"),  name="static")
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR),            name="uploads")

# ── DATABASE ───────────────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            name     TEXT,
            created  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS experiments (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER REFERENCES users(id),
            nb          INTEGER,
            ref         TEXT,
            date        TEXT,
            initiator   TEXT,
            base        TEXT,
            solvent     TEXT,
            crown       TEXT DEFAULT 'No',
            temp        REAL,
            time_h      REAL,
            mode        TEXT DEFAULT 'SMA',
            feed_rate   REAL,
            mi_ratio    REAL,
            conv        REAL,
            yield_pct   REAL,
            mn          REAL,
            mw          REAL,
            mp          REAL,
            mz          REAL,
            dndc        REAL,
            mass_rec    REAL,
            target_mn   REAL,
            appearance  TEXT,
            notes       TEXT,
            created     TEXT DEFAULT (datetime('now')),
            updated     TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS reagents (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            exp_id    INTEGER REFERENCES experiments(id) ON DELETE CASCADE,
            position  INTEGER,
            name      TEXT,
            mw        REAL,
            mmol      REAL,
            mass_mg   REAL,
            density   TEXT,
            volume_ml TEXT,
            equiv     REAL
        );

        CREATE TABLE IF NOT EXISTS gpc_files (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            exp_id    INTEGER REFERENCES experiments(id) ON DELETE CASCADE,
            filename  TEXT,
            orig_name TEXT,
            uploaded  TEXT DEFAULT (datetime('now')),
            parsed    TEXT
        );

        CREATE TABLE IF NOT EXISTS inventory (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            cas        TEXT,
            mw         REAL,
            location   TEXT,
            quantity   TEXT,
            unit       TEXT,
            supplier   TEXT,
            notes      TEXT,
            updated    TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token    TEXT PRIMARY KEY,
            user_id  INTEGER REFERENCES users(id),
            created  TEXT DEFAULT (datetime('now'))
        );
        """)
        # Default admin user: admin / labgroup2026
        pw = hashlib.sha256("labgroup2026".encode()).hexdigest()
        conn.execute("INSERT OR IGNORE INTO users (username,password,name) VALUES (?,?,?)",
                     ("admin", pw, "Administrator"))
        conn.commit()

init_db()

# ── AUTH ───────────────────────────────────────────────────────────────────
def hash_pw(pw: str) -> str:
    return hashlib.sha256(pw.encode()).hexdigest()

def get_current_user(request: Request, db: sqlite3.Connection = Depends(get_db)):
    token = request.cookies.get("session")
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    row = db.execute("SELECT u.* FROM sessions s JOIN users u ON s.user_id=u.id WHERE s.token=?", (token,)).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return dict(row)

# ── AUTH ENDPOINTS ─────────────────────────────────────────────────────────
@app.post("/api/login")
async def login(request: Request, db: sqlite3.Connection = Depends(get_db)):
    data = await request.json()
    user = db.execute("SELECT * FROM users WHERE username=? AND password=?",
                      (data["username"], hash_pw(data["password"]))).fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = secrets.token_hex(32)
    db.execute("INSERT INTO sessions (token,user_id) VALUES (?,?)", (token, user["id"]))
    db.commit()
    resp = JSONResponse({"ok": True, "name": user["name"] or user["username"]})
    resp.set_cookie("session", token, httponly=True, samesite="lax", max_age=30*24*3600)
    return resp

@app.post("/api/logout")
async def logout(request: Request, db: sqlite3.Connection = Depends(get_db)):
    token = request.cookies.get("session")
    if token:
        db.execute("DELETE FROM sessions WHERE token=?", (token,))
        db.commit()
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("session")
    return resp

@app.post("/api/register")
async def register(request: Request, db: sqlite3.Connection = Depends(get_db)):
    data = await request.json()
    try:
        db.execute("INSERT INTO users (username,password,name) VALUES (?,?,?)",
                   (data["username"], hash_pw(data["password"]), data.get("name","")))
        db.commit()
        return {"ok": True}
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Username already exists")

@app.get("/api/me")
async def me(user=Depends(get_current_user)):
    return {"id": user["id"], "username": user["username"], "name": user["name"]}

# ── EXPERIMENTS ────────────────────────────────────────────────────────────
@app.get("/api/experiments")
async def list_experiments(db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute("""
        SELECT e.*, u.username, u.name as user_name,
               (SELECT COUNT(*) FROM gpc_files g WHERE g.exp_id=e.id) as gpc_count
        FROM experiments e JOIN users u ON e.user_id=u.id
        ORDER BY e.nb DESC, e.created DESC
    """).fetchall()
    return [dict(r) for r in rows]

@app.post("/api/experiments")
async def create_experiment(request: Request, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    data = await request.json()
    reagents = data.pop("reagents", [])
    cur = db.execute("""
        INSERT INTO experiments (user_id,nb,ref,date,initiator,base,solvent,crown,temp,time_h,
            mode,feed_rate,mi_ratio,conv,yield_pct,mn,mw,mp,mz,dndc,mass_rec,target_mn,appearance,notes)
        VALUES (:user_id,:nb,:ref,:date,:initiator,:base,:solvent,:crown,:temp,:time_h,
            :mode,:feed_rate,:mi_ratio,:conv,:yield_pct,:mn,:mw,:mp,:mz,:dndc,:mass_rec,:target_mn,:appearance,:notes)
    """, {**data, "user_id": user["id"]})
    exp_id = cur.lastrowid
    _save_reagents(db, exp_id, reagents)
    db.commit()
    return {"id": exp_id}

@app.get("/api/experiments/{exp_id}")
async def get_experiment(exp_id: int, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    exp = db.execute("SELECT e.*,u.username,u.name as user_name FROM experiments e JOIN users u ON e.user_id=u.id WHERE e.id=?", (exp_id,)).fetchone()
    if not exp:
        raise HTTPException(404, "Not found")
    reagents = db.execute("SELECT * FROM reagents WHERE exp_id=? ORDER BY position", (exp_id,)).fetchall()
    files    = db.execute("SELECT * FROM gpc_files WHERE exp_id=? ORDER BY uploaded DESC", (exp_id,)).fetchall()
    return {**dict(exp), "reagents": [dict(r) for r in reagents], "gpc_files": [dict(f) for f in files]}

@app.put("/api/experiments/{exp_id}")
async def update_experiment(exp_id: int, request: Request, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    data = await request.json()
    reagents = data.pop("reagents", [])
    data["updated"] = datetime.now().isoformat()
    fields = [f"{k}=:{k}" for k in data if k != "id"]
    db.execute(f"UPDATE experiments SET {','.join(fields)} WHERE id=:id", {**data, "id": exp_id})
    db.execute("DELETE FROM reagents WHERE exp_id=?", (exp_id,))
    _save_reagents(db, exp_id, reagents)
    db.commit()
    return {"ok": True}

@app.delete("/api/experiments/{exp_id}")
async def delete_experiment(exp_id: int, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    db.execute("DELETE FROM experiments WHERE id=?", (exp_id,))
    db.commit()
    return {"ok": True}

def _save_reagents(db, exp_id, reagents):
    for i, r in enumerate(reagents):
        db.execute("""
            INSERT INTO reagents (exp_id,position,name,mw,mmol,mass_mg,density,volume_ml,equiv)
            VALUES (?,?,?,?,?,?,?,?,?)
        """, (exp_id, i, r.get("name"), r.get("mw"), r.get("mmol"),
              r.get("mass_mg"), r.get("density"), r.get("volume_ml"), r.get("equiv")))

# ── GPC FILE UPLOAD ────────────────────────────────────────────────────────
@app.post("/api/experiments/{exp_id}/gpc")
async def upload_gpc(exp_id: int, file: UploadFile = File(...),
                     db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    safe = secrets.token_hex(8) + "_" + file.filename.replace(" ","_")
    dest = UPLOAD_DIR / safe
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    # Try to parse ASTRA text report
    parsed = {}
    try:
        content = dest.read_text(errors="ignore")
        def extract(pattern):
            m = re.search(pattern, content)
            return m.group(1).strip() if m else None
        parsed = {
            "mn":       extract(r"Mn\s+([\d\.×eE\+\-]+)"),
            "mw":       extract(r"Mw\s+([\d\.×eE\+\-]+)"),
            "mp":       extract(r"Mp\s+([\d\.×eE\+\-]+)"),
            "mz":       extract(r"Mz\s+([\d\.×eE\+\-]+)"),
            "dispersity": extract(r"Mw/Mn\s+([\d\.]+)"),
            "mass_rec": extract(r"Mass Recovery \(%\)\s+([\d\.]+)"),
            "dndc":     extract(r"dn/dc \(mL/g\)\s+([\d\.]+)"),
        }
    except Exception:
        pass
    db.execute("INSERT INTO gpc_files (exp_id,filename,orig_name,parsed) VALUES (?,?,?,?)",
               (exp_id, safe, file.filename, json.dumps(parsed)))
    db.commit()
    return {"ok": True, "filename": safe, "parsed": parsed}

@app.delete("/api/gpc/{file_id}")
async def delete_gpc(file_id: int, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    row = db.execute("SELECT filename FROM gpc_files WHERE id=?", (file_id,)).fetchone()
    if row:
        try: (UPLOAD_DIR / row["filename"]).unlink()
        except: pass
        db.execute("DELETE FROM gpc_files WHERE id=?", (file_id,))
        db.commit()
    return {"ok": True}

# ── STATS FOR CHARTS ───────────────────────────────────────────────────────
@app.get("/api/stats")
async def stats(db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    exps = db.execute("""
        SELECT e.ref, e.initiator, e.base, e.solvent, e.crown, e.temp, e.mi_ratio,
               e.mn, e.mw, e.dndc, e.conv, e.yield_pct, e.nb, e.date,
               CASE WHEN e.mn>0 AND e.mw>0 THEN ROUND(e.mw/e.mn,3) ELSE NULL END as dispersity,
               CASE WHEN e.mn>0 AND e.mi_ratio>0 THEN ROUND(e.mi_ratio*74.08/e.mn,3) ELSE NULL END as mn_ratio,
               u.name as user_name
        FROM experiments e JOIN users u ON e.user_id=u.id
        WHERE e.mn IS NOT NULL OR e.mw IS NOT NULL
        ORDER BY e.nb
    """).fetchall()
    return [dict(r) for r in exps]

# ── INVENTORY ──────────────────────────────────────────────────────────────
@app.get("/api/inventory")
async def list_inventory(db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    return [dict(r) for r in db.execute("SELECT * FROM inventory ORDER BY name").fetchall()]

@app.post("/api/inventory")
async def add_inventory(request: Request, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    data = await request.json()
    cur = db.execute("INSERT INTO inventory (name,cas,mw,location,quantity,unit,supplier,notes) VALUES (:name,:cas,:mw,:location,:quantity,:unit,:supplier,:notes)", data)
    db.commit()
    return {"id": cur.lastrowid}

@app.put("/api/inventory/{item_id}")
async def update_inventory(item_id: int, request: Request, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    data = await request.json()
    data["updated"] = datetime.now().isoformat()
    fields = [f"{k}=:{k}" for k in data if k != "id"]
    db.execute(f"UPDATE inventory SET {','.join(fields)} WHERE id=:id", {**data, "id": item_id})
    db.commit()
    return {"ok": True}

@app.delete("/api/inventory/{item_id}")
async def delete_inventory(item_id: int, db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    db.execute("DELETE FROM inventory WHERE id=?", (item_id,))
    db.commit()
    return {"ok": True}

# ── EXPORT CSV ─────────────────────────────────────────────────────────────
@app.get("/api/export/csv")
async def export_csv(db: sqlite3.Connection = Depends(get_db), user=Depends(get_current_user)):
    rows = db.execute("""
        SELECT e.nb, e.ref, e.date, u.name as researcher, e.initiator, e.base, e.solvent,
               e.crown, e.temp, e.time_h, e.mode, e.feed_rate, e.mi_ratio,
               ROUND(e.mi_ratio*74.08) as mn_theo, e.conv, e.yield_pct,
               e.mn, e.mw, e.mp, e.mz,
               CASE WHEN e.mn>0 AND e.mw>0 THEN ROUND(e.mw/e.mn,3) ELSE NULL END as dispersity,
               CASE WHEN e.mn>0 AND e.mi_ratio>0 THEN ROUND(e.mi_ratio*74.08/e.mn,3) ELSE NULL END as mn_ratio,
               e.dndc, e.mass_rec, e.appearance, e.notes
        FROM experiments e JOIN users u ON e.user_id=u.id ORDER BY e.nb
    """).fetchall()
    headers = ["Nb","EXP_REF","Date","Researcher","Initiator","Base","Solvent","Crown","T_C",
               "Time_h","Mode","FeedRate","M_I","MnTheo","Conv","Yield","Mn","Mw","Mp","Mz",
               "Dispersity","MnRatio","dndc","MassRec","Appearance","Notes"]
    lines = [",".join(headers)]
    for r in rows:
        vals = [str(v).replace(",",";") if v is not None else "" for v in dict(r).values()]
        lines.append(",".join(vals))
    from fastapi.responses import Response
    return Response("\n".join(lines), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=experiments.csv"})

# ── SERVE FRONTEND ─────────────────────────────────────────────────────────
@app.get("/{full_path:path}", response_class=HTMLResponse)
async def serve_frontend(full_path: str):
    return FileResponse(BASE_DIR / "static" / "index.html")

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
