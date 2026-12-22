from __future__ import annotations
import os, sqlite3, secrets, hashlib, hmac, time, string, json, subprocess
from pathlib import Path
from contextlib import contextmanager
from typing import Optional
from fastapi import FastAPI, HTTPException, Request, Response, Header
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("EL_DB_PATH", str(ROOT / "data" / "easylearn.db")))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
ADMIN_PASSWORD = os.getenv("EL_ADMIN_PASSWORD", "")
APP_SECRET = os.getenv("EL_APP_SECRET", "")
VM_RAM_DEFAULT = int(os.getenv("EL_VM_RAM_MB", "4096"))
RESERVE_DEFAULT = int(os.getenv("EL_RESERVE_RAM_MB", "4096"))
VM_DISK_GB_DEFAULT = int(os.getenv("EL_VM_DISK_GB", "32"))
IDLE_SECONDS = int(os.getenv("EL_IDLE_MINUTES", "10")) * 60
CODE_ALPHABET = string.ascii_uppercase + string.digits
app = FastAPI(title="EasyLearn", version="0.3.0")
app.mount("/static", StaticFiles(directory=ROOT / "web" / "static"), name="static")

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()

def ts() -> int: return int(time.time())
def digest(value: str) -> str:
    return hmac.new(APP_SECRET.encode(), value.encode(), hashlib.sha256).hexdigest()
def pw_hash(value: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.pbkdf2_hmac("sha256", value.encode(), salt, 310000).hex()
def pw_check(value: str, stored: str) -> bool:
    try:
        s, d = stored.split("$", 1)
        got = hashlib.pbkdf2_hmac("sha256", value.encode(), bytes.fromhex(s), 310000).hex()
        return hmac.compare_digest(got, d)
    except Exception: return False

def init():
    if len(APP_SECRET) < 32: raise RuntimeError("EL_APP_SECRET must be at least 32 characters.")
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS admins(id INTEGER PRIMARY KEY CHECK(id=1), password_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS admin_sessions(token_hash TEXT PRIMARY KEY, expires_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS user_sessions(token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS nodes(id TEXT PRIMARY KEY, name TEXT NOT NULL, os TEXT NOT NULL,
          gpu TEXT NOT NULL DEFAULT 'unknown', driver TEXT NOT NULL DEFAULT 'none',
          token_hash TEXT NOT NULL, total_mb INTEGER NOT NULL DEFAULT 0, available_mb INTEGER NOT NULL DEFAULT 0,
          cpu REAL NOT NULL DEFAULT 0, gpu_name TEXT NOT NULL DEFAULT '', storage_path TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT 'worker', online INTEGER NOT NULL DEFAULT 0,
          last_seen INTEGER NOT NULL DEFAULT 0, version TEXT NOT NULL DEFAULT '', stream_url TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, label TEXT NOT NULL, code_hash TEXT UNIQUE NOT NULL,
          enabled INTEGER NOT NULL DEFAULT 1, created_at INTEGER NOT NULL, vm_id TEXT);
        CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
          node_id TEXT REFERENCES nodes(id), status TEXT NOT NULL, created_at INTEGER NOT NULL,
          last_active INTEGER NOT NULL, ram_mb INTEGER NOT NULL, disk_gb INTEGER NOT NULL,
          progress INTEGER NOT NULL DEFAULT 0, stage TEXT NOT NULL DEFAULT 'In Warteschlange',
          error TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY, user_id TEXT UNIQUE NOT NULL REFERENCES users(id),
          created_at INTEGER NOT NULL);
        """)
        node_columns = {r["name"] for r in c.execute("PRAGMA table_info(nodes)")}
        if "storage_path" not in node_columns: c.execute("ALTER TABLE nodes ADD COLUMN storage_path TEXT NOT NULL DEFAULT ''")
        if "role" not in node_columns: c.execute("ALTER TABLE nodes ADD COLUMN role TEXT NOT NULL DEFAULT 'worker'")
        if "stream_url" not in node_columns: c.execute("ALTER TABLE nodes ADD COLUMN stream_url TEXT NOT NULL DEFAULT ''")
        session_columns = {r["name"] for r in c.execute("PRAGMA table_info(sessions)")}
        if "progress" not in session_columns: c.execute("ALTER TABLE sessions ADD COLUMN progress INTEGER NOT NULL DEFAULT 0")
        if "stage" not in session_columns: c.execute("ALTER TABLE sessions ADD COLUMN stage TEXT NOT NULL DEFAULT 'In Warteschlange'")
        if "error" not in session_columns: c.execute("ALTER TABLE sessions ADD COLUMN error TEXT NOT NULL DEFAULT ''")
        user_columns = {r["name"] for r in c.execute("PRAGMA table_info(users)")}
        if "vm_ram_mb" not in user_columns: c.execute("ALTER TABLE users ADD COLUMN vm_ram_mb INTEGER")
        if "vm_disk_gb" not in user_columns: c.execute("ALTER TABLE users ADD COLUMN vm_disk_gb INTEGER")
        if "vm_id" not in user_columns: c.execute("ALTER TABLE users ADD COLUMN vm_id TEXT")
        if "delete_pending" not in user_columns: c.execute("ALTER TABLE users ADD COLUMN delete_pending INTEGER NOT NULL DEFAULT 0")
        for row in c.execute("SELECT id FROM users WHERE vm_id IS NULL").fetchall():
            c.execute("UPDATE users SET vm_id=? WHERE id=?", (secrets.token_hex(16), row["id"]))
        if not c.execute("SELECT id FROM admins WHERE id=1").fetchone():
            if not ADMIN_PASSWORD: raise RuntimeError("Set EL_ADMIN_PASSWORD for the first startup.")
            c.execute("INSERT INTO admins(id,password_hash) VALUES(1,?)", (pw_hash(ADMIN_PASSWORD),))
        for k,v in {"vm_ram_mb":str(VM_RAM_DEFAULT),"reserve_mb":str(RESERVE_DEFAULT),"disk_gb":str(VM_DISK_GB_DEFAULT)}.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)",(k,v))

ADMIN_SESSIONS: dict[str,int] = {}
LOGIN_FAILURES: dict[str,list[int]] = {}
@app.on_event("startup")
def startup():
    init()
    # Uvicorn has already bound the master socket before the application startup hook.
    # Start ws-scrcpy-web only now, so it detects port 8000 as occupied and falls back to 8001.
    if os.name == "nt":
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "Start-Service -Name 'WsScrcpyWeb' -ErrorAction Stop; "
                 "(Get-Service -Name 'WsScrcpyWeb' -ErrorAction Stop).WaitForStatus('Running', [TimeSpan]::FromSeconds(30)); "
                 "Write-Output 'ws-scrcpy-web started after EasyLearn master.'"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
            )
            if result.returncode == 0:
                print(result.stdout.strip() or "ws-scrcpy-web started after EasyLearn master.")
            else:
                print("ws-scrcpy-web could not be started:", (result.stderr or result.stdout).strip()[-1500:])
        except Exception as exc:
            print("ws-scrcpy-web startup warning:", exc)

def require_admin(request: Request):
    token = request.cookies.get("el_admin", "")
    if not token: raise HTTPException(401, "Admin login required")
    with db() as c:
        row = c.execute("SELECT expires_at FROM admin_sessions WHERE token_hash=?", (digest(token),)).fetchone()
        if not row or row["expires_at"] < ts():
            c.execute("DELETE FROM admin_sessions WHERE token_hash=?", (digest(token),))
            raise HTTPException(401, "Admin login required")

def require_user_session(request: Request) -> str:
    token = request.cookies.get("el_user", "")
    if not token:
        raise HTTPException(401, "EasyLearn-Anmeldung erforderlich")
    token_hash = digest(token)
    with db() as c:
        row = c.execute("SELECT user_id,expires_at FROM user_sessions WHERE token_hash=?", (token_hash,)).fetchone()
        if not row or row["expires_at"] < ts():
            c.execute("DELETE FROM user_sessions WHERE token_hash=?", (token_hash,))
            raise HTTPException(401, "EasyLearn-Sitzung abgelaufen. Bitte erneut anmelden.")
        user = c.execute("SELECT enabled FROM users WHERE id=?", (row["user_id"],)).fetchone()
        if not user or not user["enabled"]:
            c.execute("DELETE FROM user_sessions WHERE token_hash=?", (token_hash,))
            raise HTTPException(403, "EasyLearn-Zugang ist gesperrt.")
        return row["user_id"]

def node_auth(node_id: str, token: str):
    with db() as c:
        row = c.execute("SELECT token_hash FROM nodes WHERE id=?", (node_id,)).fetchone()
    if not row or not hmac.compare_digest(row["token_hash"], digest(token)):
        raise HTTPException(401, "Invalid node credentials")

def capacity(c, node, requested_ram_mb=None):
    reserve = int(c.execute("SELECT value FROM settings WHERE key='reserve_mb'").fetchone()[0])
    default_ram = int(c.execute("SELECT value FROM settings WHERE key='vm_ram_mb'").fetchone()[0])
    used = c.execute("SELECT COALESCE(SUM(ram_mb),0) mb FROM sessions WHERE node_id=? AND status IN ('requested','starting','running','idle','stopping')", (node["id"],)).fetchone()["mb"]
    free_mb = max(0, int(node["total_mb"]) - reserve - int(used))
    if requested_ram_mb is not None:
        return 1 if free_mb >= requested_ram_mb else 0
    return free_mb // default_ram

def expire_idle_sessions(c):
    # Keep disconnected sessions reserved for ten minutes, then request a node-side shutdown.
    cutoff = ts() - IDLE_SECONDS
    c.execute("UPDATE sessions SET status='stopping' WHERE status IN ('running','idle') AND last_active<?", (cutoff,))

def schedule_waiting(c):
    expire_idle_sessions(c)
    waiting = c.execute("SELECT q.id queue_id,q.user_id FROM queue q ORDER BY q.created_at").fetchall()
    for q in waiting:
        user = c.execute("SELECT vm_ram_mb,vm_disk_gb FROM users WHERE id=?", (q["user_id"],)).fetchone()
        default_ram = int(c.execute("SELECT value FROM settings WHERE key='vm_ram_mb'").fetchone()[0])
        default_disk = int(c.execute("SELECT value FROM settings WHERE key='disk_gb'").fetchone()[0])
        ram = int(user["vm_ram_mb"] or default_ram)
        disk = int(user["vm_disk_gb"] or default_disk)
        nodes = c.execute("SELECT * FROM nodes WHERE online=1 ORDER BY (available_mb - cpu*20) DESC").fetchall()
        chosen = next((n for n in nodes if capacity(c,n,ram)>0), None)
        if not chosen: break
        sid = secrets.token_hex(16)
        c.execute("""INSERT INTO sessions(id,user_id,node_id,status,created_at,last_active,ram_mb,disk_gb,progress,stage,error)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                  (sid,q["user_id"],chosen["id"],"requested",ts(),ts(),ram,disk,2,"Worker-Auftrag wird vorbereitet",""))
        c.execute("DELETE FROM queue WHERE id=?", (q["queue_id"],))

class LoginIn(BaseModel): password: str
class ConnectIn(BaseModel): code: str = Field(min_length=16,max_length=16)
class NodeCreate(BaseModel):
    name: str = Field(min_length=1,max_length=80)
    os: str = Field(pattern="^(windows|linux)$")
    storage_path: str = Field(min_length=1,max_length=500)
    role: str = Field(default="worker",pattern="^(master|worker)$")

class NodeStorageIn(BaseModel):
    storage_path: str = Field(min_length=1,max_length=500)
class Heartbeat(BaseModel):
    total_mb: int = Field(ge=512)
    available_mb: int = Field(ge=0)
    cpu: float = Field(ge=0,le=100)
    gpu_name: str = ""
    gpu: str = "integrated"
    driver: str = "none"
    version: str = "dev"
    stream_url: str = ""
class UserCreate(BaseModel):
    label: str = Field(default="User",max_length=80)
    vm_ram_mb: int | None = Field(default=None,ge=2048,le=65536)
    vm_disk_gb: int | None = Field(default=None,ge=8,le=512)
class UserResourcesIn(BaseModel):
    vm_ram_mb: int | None = Field(default=None,ge=2048,le=65536)
    vm_disk_gb: int | None = Field(default=None,ge=8,le=512)
class SettingsIn(BaseModel):
    vm_ram_mb: int = Field(ge=2048,le=65536)
    reserve_mb: int = Field(ge=512,le=262144)
    disk_gb: int = Field(default=32,ge=8,le=512)

class SessionProgress(BaseModel):
    progress: int = Field(ge=0,le=100)
    stage: str = Field(min_length=1,max_length=160)
    error: str = Field(default="",max_length=1000)

@app.get("/", response_class=HTMLResponse)
def home():
    return (ROOT/"web"/"index.html").read_text(encoding="utf-8")

@app.post("/api/admin/login")
def admin_login(data: LoginIn, request: Request, response: Response):
    client_ip = request.headers.get("CF-Connecting-IP") or (request.client.host if request.client else "unknown")
    now = ts()
    recent = [t for t in LOGIN_FAILURES.get(client_ip, []) if now - t < 900]
    if len(recent) >= 5:
        raise HTTPException(429, "Too many login attempts. Try again in 15 minutes.")
    with db() as c: saved=c.execute("SELECT password_hash FROM admins WHERE id=1").fetchone()[0]
    if not pw_check(data.password,saved):
        recent.append(now)
        LOGIN_FAILURES[client_ip] = recent
        raise HTTPException(401,"Invalid password")
    LOGIN_FAILURES.pop(client_ip, None)
    token=secrets.token_urlsafe(32)
    with db() as c: c.execute("INSERT INTO admin_sessions(token_hash,expires_at) VALUES(?,?)",(digest(token),ts()+8*3600))
    response.set_cookie("el_admin",token,httponly=True,samesite="strict",secure=(request.url.scheme == "https"),max_age=8*3600)
    return {"ok":True}

@app.post("/api/admin/logout")
def admin_logout(request: Request, response: Response):
    token=request.cookies.get("el_admin",""); ADMIN_SESSIONS.pop(token,None)
    with db() as c: c.execute("DELETE FROM admin_sessions WHERE token_hash=?",(digest(token),))
    response.delete_cookie("el_admin"); return {"ok":True}

@app.get("/api/admin/overview")
def overview(request: Request):
    require_admin(request)
    with db() as c:
        nodes=[dict(x) for x in c.execute("SELECT id,name,os,gpu,gpu_name,driver,storage_path,role,total_mb,available_mb,cpu,online,last_seen,version,stream_url FROM nodes")]
        users=[dict(x) for x in c.execute("SELECT id,label,enabled,created_at,vm_ram_mb,vm_disk_gb FROM users ORDER BY created_at DESC")]
        sessions=[dict(x) for x in c.execute("SELECT * FROM sessions ORDER BY created_at DESC")]
        queue=[dict(x) for x in c.execute("SELECT q.id,u.label,q.created_at FROM queue q JOIN users u ON u.id=q.user_id ORDER BY q.created_at")]
        settings={x["key"]:int(x["value"]) for x in c.execute("SELECT * FROM settings")}
    return {"nodes":nodes,"users":users,"sessions":sessions,"queue":queue,"settings":settings}

@app.post("/api/admin/nodes")
def create_node(data: NodeCreate, request: Request):
    require_admin(request)
    if data.role == "master": raise HTTPException(400,"Use the dedicated master registration button.")
    nid=secrets.token_hex(12); token=secrets.token_urlsafe(36)
    with db() as c: c.execute("INSERT INTO nodes(id,name,os,token_hash,storage_path,role) VALUES(?,?,?,?,?,?)",(nid,data.name,data.os,digest(token),data.storage_path,"worker"))
    return {"id":nid,"token":token,"warning":"Copy this token now. It cannot be retrieved again."}

@app.post("/api/admin/master")
def create_master(request: Request):
    require_admin(request)
    nid=secrets.token_hex(12); token=secrets.token_urlsafe(36)
    with db() as c:
        if c.execute("SELECT 1 FROM nodes WHERE role='master'").fetchone(): raise HTTPException(409,"Master node already exists.")
        c.execute("INSERT INTO nodes(id,name,os,token_hash,storage_path,role) VALUES(?,?,?,?,?,?)",(nid,"Master","windows",digest(token),r"E:\EasyLearn\VMs","master"))
    return {"id":nid,"token":token,"storage_path":r"E:\EasyLearn\VMs","warning":"Save this token now; it is shown only once."}

@app.post("/api/admin/nodes/{node_id}/storage")
def update_node_storage(node_id: str, data: NodeStorageIn, request: Request):
    require_admin(request)
    with db() as c:
        node=c.execute("SELECT role FROM nodes WHERE id=?",(node_id,)).fetchone()
        if not node: raise HTTPException(404,"Node not found")
        if node["role"]=="master": raise HTTPException(400,"Master storage is fixed to E:\\EasyLearn\\VMs.")
        c.execute("UPDATE nodes SET storage_path=? WHERE id=?",(data.storage_path,node_id))
    return {"ok":True,"storage_path":data.storage_path}

@app.post("/api/admin/users")
def create_user(data: UserCreate, request: Request):
    require_admin(request)
    code="".join(secrets.choice(CODE_ALPHABET) for _ in range(16))
    uid=secrets.token_hex(12)
    with db() as c:
        vm_id=secrets.token_hex(16)
        c.execute("INSERT INTO users(id,label,code_hash,enabled,created_at,vm_ram_mb,vm_disk_gb,vm_id) VALUES(?,?,?,?,?,?,?,?)",
                  (uid,data.label,digest(code),1,ts(),data.vm_ram_mb,data.vm_disk_gb,vm_id))
    return {"id":uid,"label":data.label,"code":code,"vm_ram_mb":data.vm_ram_mb,"vm_disk_gb":data.vm_disk_gb}

@app.delete("/api/admin/users/{user_id}")
def delete_user(user_id: str, request: Request):
    require_admin(request)
    with db() as c:
        user = c.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            raise HTTPException(404, "User not found")
        c.execute("UPDATE users SET enabled=0, delete_pending=1 WHERE id=?", (user_id,))
        c.execute("DELETE FROM queue WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))
        c.execute("""UPDATE sessions SET status='stopping',stage='Benutzerkonto wird gelöscht'
                     WHERE user_id=? AND status IN ('requested','starting','running','idle')""", (user_id,))
        active = c.execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id=? AND status IN ('requested','starting','running','idle','stopping')", (user_id,)).fetchone()["n"]
        if active:
            return {"ok": True, "pending": True, "message": "Android-VM wird beendet. Das Benutzerkonto wird anschließend gelöscht."}
        c.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM users WHERE id=?", (user_id,))
    return {"ok": True, "pending": False}

@app.post("/api/admin/users/{user_id}/resources")
def update_user_resources(user_id: str, data: UserResourcesIn, request: Request):
    require_admin(request)
    with db() as c:
        cur = c.execute("UPDATE users SET vm_ram_mb=?,vm_disk_gb=? WHERE id=?",
                        (data.vm_ram_mb,data.vm_disk_gb,user_id))
        if not cur.rowcount: raise HTTPException(404,"User not found")
    return {"ok":True,"vm_ram_mb":data.vm_ram_mb,"vm_disk_gb":data.vm_disk_gb}

@app.post("/api/admin/users/{user_id}/enabled")
def toggle_user(user_id: str, enabled: bool, request: Request):
    require_admin(request)
    with db() as c:
        cur=c.execute("UPDATE users SET enabled=? WHERE id=?",(int(enabled),user_id))
        if not cur.rowcount: raise HTTPException(404,"User not found")
        if not enabled:
            c.execute("DELETE FROM queue WHERE user_id=?",(user_id,))
            c.execute("UPDATE sessions SET status='stopping' WHERE user_id=? AND status IN ('requested','starting','running','idle')",(user_id,))
    return {"ok":True}

@app.post("/api/admin/settings")
def update_settings(data: SettingsIn, request: Request):
    require_admin(request)
    with db() as c:
        for k,v in data.model_dump().items(): c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(k,str(v)))
        schedule_waiting(c)
    return {"ok":True}

@app.post("/api/admin/password")
def change_password(data: LoginIn, request: Request):
    require_admin(request)
    if len(data.password)<14: raise HTTPException(400,"Use at least 14 characters.")
    with db() as c: c.execute("UPDATE admins SET password_hash=? WHERE id=1",(pw_hash(data.password),))
    ADMIN_SESSIONS.clear()
    with db() as c: c.execute("DELETE FROM admin_sessions")
    return {"ok":True,"message":"Password changed; log in again."}

@app.post("/api/node/{node_id}/heartbeat")
def heartbeat(node_id: str, data: Heartbeat, x_node_token: str=Header(default="")):
    node_auth(node_id,x_node_token)
    with db() as c:
        expire_idle_sessions(c)
        c.execute("""UPDATE nodes SET total_mb=?,available_mb=?,cpu=?,gpu_name=?,gpu=?,driver=?,online=1,last_seen=?,version=?,stream_url=? WHERE id=?""",
          (data.total_mb,data.available_mb,data.cpu,data.gpu_name,data.gpu,data.driver,ts(),data.version,data.stream_url,node_id))
        schedule_waiting(c)
    return {"ok":True,"desired_version":"main"}

@app.get("/api/node/{node_id}/work")
def node_work(node_id: str, x_node_token: str=Header(default="")):
    node_auth(node_id,x_node_token)
    with db() as c:
        rows=c.execute("SELECT * FROM sessions WHERE node_id=? AND status='requested'",(node_id,)).fetchall()
        stopping=c.execute("SELECT s.id,u.vm_id FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.node_id=? AND s.status='stopping'",(node_id,)).fetchall()
        node=c.execute("SELECT storage_path FROM nodes WHERE id=?",(node_id,)).fetchone()
        jobs=[]
        for x in rows:
            item=dict(x)
            user=c.execute("SELECT vm_id FROM users WHERE id=?", (item["user_id"],)).fetchone()
            item.update({"vm_id":user["vm_id"],"storage_path":node["storage_path"]})
            jobs.append(item)
        for r in rows:
            c.execute("UPDATE sessions SET status='starting',progress=4,stage='Worker hat den Auftrag erhalten' WHERE id=?",(r["id"],))
    return {"jobs":jobs,"stop_jobs":[{"session_id":x["id"],"vm_id":x["vm_id"]} for x in stopping]}

@app.post("/api/node/{node_id}/session/{session_id}/status")
def node_session_status(node_id: str, session_id: str, status: str, x_node_token: str=Header(default="")):
    node_auth(node_id,x_node_token)
    if status not in {"running","failed","stopped"}: raise HTTPException(400,"Unsupported status")
    with db() as c:
        session = c.execute("SELECT user_id FROM sessions WHERE id=? AND node_id=?", (session_id,node_id)).fetchone()
        final_progress = 100 if status == "running" else 0
        final_stage = "Android ist bereit" if status == "running" else ("VM-Erstellung fehlgeschlagen" if status == "failed" else "Android wurde beendet")
        cur=c.execute("UPDATE sessions SET status=?,last_active=?,progress=?,stage=? WHERE id=? AND node_id=?",
                      (status,ts(),final_progress,final_stage,session_id,node_id))
        if not cur.rowcount: raise HTTPException(404,"Session not found")
        if status in {"stopped","failed"} and session:
            user = c.execute("SELECT delete_pending FROM users WHERE id=?", (session["user_id"],)).fetchone()
            if user and user["delete_pending"]:
                active = c.execute("SELECT COUNT(*) AS n FROM sessions WHERE user_id=? AND status IN ('requested','starting','running','idle','stopping')", (session["user_id"],)).fetchone()["n"]
                if not active:
                    c.execute("DELETE FROM sessions WHERE user_id=?", (session["user_id"],))
                    c.execute("DELETE FROM users WHERE id=?", (session["user_id"],))
        schedule_waiting(c)
    return {"ok":True}

@app.post("/api/connect")
def connect_user(data: ConnectIn, request: Request, response: Response):
    code = data.code
    with db() as c:
        user=c.execute("SELECT * FROM users WHERE code_hash=?",(digest(code.strip().upper()),)).fetchone()
        if not user or not user["enabled"]: raise HTTPException(403,"Invalid or disabled code")
        existing_token = request.cookies.get("el_user", "")
        existing = c.execute("SELECT user_id,expires_at FROM user_sessions WHERE token_hash=?", (digest(existing_token),)).fetchone() if existing_token else None
        if not existing or existing["user_id"] != user["id"] or existing["expires_at"] < ts():
            if existing_token:
                c.execute("DELETE FROM user_sessions WHERE token_hash=?", (digest(existing_token),))
            token = secrets.token_urlsafe(32)
            expires = ts() + 12 * 3600
            c.execute("INSERT INTO user_sessions(token_hash,user_id,expires_at) VALUES(?,?,?)", (digest(token), user["id"], expires))
            response.set_cookie("el_user", token, httponly=True, samesite="strict", secure=(request.url.scheme == "https"), max_age=12*3600, path="/")
        active=c.execute("SELECT * FROM sessions WHERE user_id=? AND status IN ('requested','starting','running','idle')",(user["id"],)).fetchone()
        if active:
            c.execute("UPDATE sessions SET last_active=?,status=CASE WHEN status='idle' THEN 'running' ELSE status END WHERE id=?",(ts(),active["id"]))
            node=c.execute("SELECT stream_url FROM nodes WHERE id=?",(active["node_id"],)).fetchone()
            return {"status":active["status"],"session_id":active["id"],"node_id":active["node_id"],"stream_url":node["stream_url"] if node else "",
                    "progress":active["progress"],"stage":active["stage"],"error":active["error"]}
        qid=secrets.token_hex(12)
        c.execute("INSERT OR IGNORE INTO queue VALUES(?,?,?)",(qid,user["id"],ts()))
        schedule_waiting(c)
        active=c.execute("SELECT * FROM sessions WHERE user_id=? AND status IN ('requested','starting','running','idle')",(user["id"],)).fetchone()
        if active:
            node=c.execute("SELECT stream_url FROM nodes WHERE id=?",(active["node_id"],)).fetchone()
            return {"status":active["status"],"session_id":active["id"],"node_id":active["node_id"],"stream_url":node["stream_url"] if node else "",
                    "progress":active["progress"],"stage":active["stage"],"error":active["error"]}
        pos=c.execute("SELECT COUNT(*) n FROM queue WHERE created_at <= (SELECT created_at FROM queue WHERE user_id=?)",(user["id"],)).fetchone()["n"]
        return {"status":"queued","position":pos}

@app.post("/api/node/{node_id}/session/{session_id}/progress")
def node_session_progress(node_id: str, session_id: str, data: SessionProgress, x_node_token: str=Header(default="")):
    node_auth(node_id,x_node_token)
    with db() as c:
        cur=c.execute("""UPDATE sessions SET progress=?,stage=?,error=?,last_active=?
                         WHERE id=? AND node_id=? AND status IN ('starting','running')""",
                      (data.progress,data.stage,data.error,ts(),session_id,node_id))
        if not cur.rowcount: raise HTTPException(404,"Session not found or no longer starting")
    return {"ok":True}

@app.get("/api/session/{session_id}")
def session_status(session_id: str, request: Request):
    user_id = require_user_session(request)
    with db() as c:
        row=c.execute("""SELECT s.id,s.status,s.progress,s.stage,s.error,n.stream_url
                         FROM sessions s LEFT JOIN nodes n ON n.id=s.node_id
                         WHERE s.id=? AND s.user_id=?""",(session_id,user_id)).fetchone()
        if not row: raise HTTPException(404,"Session not found")
        return dict(row)

@app.post("/api/session/{session_id}/activity")
def activity(session_id: str, request: Request):
    user_id = require_user_session(request)
    with db() as c:
        cur=c.execute("UPDATE sessions SET last_active=?,status='running' WHERE id=? AND user_id=? AND status IN ('running','idle')",(ts(),session_id,user_id))
        if not cur.rowcount: raise HTTPException(404,"Session unavailable")
    return {"ok":True}

@app.post("/api/logout")
def user_logout(request: Request, response: Response):
    token = request.cookies.get("el_user", "")
    if token:
        with db() as c:
            c.execute("DELETE FROM user_sessions WHERE token_hash=?", (digest(token),))
    response.delete_cookie("el_user", path="/", httponly=True, samesite="strict")
    return {"ok":True}

@app.post("/api/admin/android-image")
def start_android_image_download(request: Request):
    require_admin(request)
    if os.name != "nt": raise HTTPException(400,"Der automatische BlissOS-Downloader ist derzeit nur für Windows verfügbar.")
    script=ROOT/"scripts"/"download_android.ps1"
    if not script.is_file(): raise HTTPException(500,"Downloader-Skript fehlt.")
    target=Path(r"E:\\EasyLearn\\VMs\\images")
    target.mkdir(parents=True,exist_ok=True)
    state=target/"android-image-status.json"
    if state.exists():
        try:
            current=json.loads(state.read_text(encoding="utf-8-sig"))
            if current.get("state") in {"downloading-checksum","downloading","verifying"}:
                return {"ok":True,"state":current.get("state"),"message":"Download läuft bereits."}
        except Exception: pass
    log=target/"android-image-download.log"
    with log.open("a",encoding="utf-8") as output:
        subprocess.Popen(["powershell.exe","-NoProfile","-ExecutionPolicy","Bypass","-File",str(script)],
          cwd=str(ROOT),stdout=output,stderr=subprocess.STDOUT,
          creationflags=getattr(subprocess,"DETACHED_PROCESS",0)|getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
    return {"ok":True,"state":"started","message":"Download gestartet. Das Image wird nach dem Download per SHA-256 geprüft."}

@app.get("/api/admin/android-image")
def android_image_status(request: Request):
    require_admin(request)
    state=Path(r"E:\\EasyLearn\\VMs\\images\\android-image-status.json")
    if not state.exists(): return {"state":"not_started","message":"Noch kein Android-Image heruntergeladen."}
    try: return json.loads(state.read_text(encoding="utf-8-sig"))
    except Exception: return {"state":"unknown","message":"Statusdatei ist noch nicht lesbar."}

@app.get("/api/health")
def health(): return {"ok":True,"service":"EasyLearn","version":"0.3.0"}
