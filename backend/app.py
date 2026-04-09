"""
AI-Based Skill Gap → Career Mapper
Backend API — Flask + SQLite + Scikit-learn + JWT Auth
"""

from flask import Flask, request, jsonify, g
from flask_cors import CORS
import sqlite3, csv, os, re, json
from datetime import datetime
from functools import wraps
import hashlib, hmac, secrets, base64, time
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

app = Flask(__name__)
CORS(app, supports_credentials=True)

DB_PATH  = os.path.join(os.path.dirname(__file__), "skillmapper.db")
CSV_PATH = os.path.join(os.path.dirname(__file__), "career_roles.csv")
SECRET   = os.environ.get("SECRET_KEY", "skillmapper-dev-secret-change-in-prod")

ICON_MAP = {
    "FSD": "⚡", "DS": "🧠", "DVE": "🔧", "CSA": "🛡️",
    "AML": "🤖", "PM": "📊"
}

# ─────────────────────────────────────────────────────────
# MINIMAL JWT  (no PyJWT needed)
# ─────────────────────────────────────────────────────────

def _b64enc(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

def _sign(msg: str) -> str:
    return _b64enc(hmac.new(SECRET.encode(), msg.encode(), hashlib.sha256).digest())

def create_token(payload: dict, hours: int = 24) -> str:
    p = {**payload, "exp": int(time.time()) + hours * 3600}
    header = _b64enc(json.dumps({"alg":"HS256","typ":"JWT"}).encode())
    body   = _b64enc(json.dumps(p).encode())
    return f"{header}.{body}.{_sign(header+'.'+body)}"

def verify_token(token: str):
    try:
        header, body, sig = token.split(".")
        if not hmac.compare_digest(sig, _sign(header + "." + body)):
            return None
        pad = "=" * (-len(body) % 4)
        payload = json.loads(base64.urlsafe_b64decode(body + pad))
        if payload.get("exp", 0) < time.time():
            return None
        return payload
    except Exception:
        return None

# ─────────────────────────────────────────────────────────
# PASSWORD HASHING
# ─────────────────────────────────────────────────────────

def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 260000)
    return f"{salt}:{h.hex()}"

def check_password(pw: str, stored: str) -> bool:
    try:
        salt, h = stored.split(":", 1)
        return hmac.compare_digest(
            hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 260000).hex(), h
        )
    except Exception:
        return False

# ─────────────────────────────────────────────────────────
# AUTH DECORATORS
# ─────────────────────────────────────────────────────────

def get_current_user():
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    payload = verify_token(auth[7:])
    if not payload:
        return None
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id=?", (payload["user_id"],)).fetchone()
    conn.close()
    return dict(row) if row else None

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({"error": "Authentication required. Please log in."}), 401
        g.user = user
        return f(*args, **kwargs)
    return wrapper

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({"error": "Authentication required. Please log in."}), 401
            if user["role"] not in roles:
                return jsonify({"error": f"Access denied. This page requires role: {' or '.join(roles)}."}), 403
            g.user = user
            return f(*args, **kwargs)
        return wrapper
    return decorator

# ─────────────────────────────────────────────────────────
# DATABASE
# ─────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL,
            email      TEXT    UNIQUE NOT NULL,
            password   TEXT    NOT NULL,
            role       TEXT    NOT NULL DEFAULT 'learner'
                               CHECK(role IN ('learner','mentor','admin')),
            created_at TEXT    DEFAULT (datetime('now'))
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS assessments (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER NOT NULL,
            target_role     TEXT    NOT NULL,
            skills_json     TEXT    NOT NULL,
            readiness_score REAL    NOT NULL,
            gaps_json       TEXT,
            strengths_json  TEXT,
            created_at      TEXT    DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS career_roles (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            role_name   TEXT UNIQUE NOT NULL,
            icon        TEXT DEFAULT 'GEN',
            color       TEXT DEFAULT '#6C63FF',
            skills_json TEXT NOT NULL,
            created_at  TEXT DEFAULT (datetime('now'))
        )
    """)

    conn.commit()
    conn.close()
    _seed_admin()
    load_csv_into_db()

def _seed_admin():
    conn = get_db()
    exists = conn.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if not exists:
        conn.execute(
            "INSERT INTO users (name, email, password, role) VALUES (?,?,?,?)",
            ("Admin", "admin@skillmapper.com", hash_password("admin123"), "admin")
        )
        conn.commit()
        print("  → Default admin created: admin@skillmapper.com / admin123")
    conn.close()

def load_csv_into_db():
    conn = get_db()
    c = conn.cursor()
    count = c.execute("SELECT COUNT(*) FROM career_roles").fetchone()[0]
    if count == 0 and os.path.exists(CSV_PATH):
        with open(CSV_PATH, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            for row in reader:
                skills = {}
                for k, v in row.items():
                    if k in ('role_name', 'icon', 'color'):
                        continue
                    val = v[0] if isinstance(v, list) else v
                    val = str(val).strip()
                    if val.isdigit() and int(val) > 0:
                        skills[k] = int(val)
                c.execute(
                    "INSERT OR IGNORE INTO career_roles (role_name, icon, color, skills_json) VALUES (?,?,?,?)",
                    (row['role_name'], row.get('icon','GEN'), row.get('color','#6C63FF'), json.dumps(skills))
                )
        conn.commit()
    conn.close()

# ─────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────

def sanitize(s, n=100):
    return re.sub(r'[<>"\';]', '', str(s).strip())[:n]

def validate_skills(skills):
    if not skills or not isinstance(skills, dict):
        return False, "Skills must be a non-empty object."
    for k, v in skills.items():
        if not isinstance(v, (int, float)) or not (0 <= float(v) <= 10):
            return False, f"Skill '{k}' value must be 0–10."
    return True, ""

def compute_readiness(user_skills, role_skills):
    keys = sorted(set(list(user_skills) + list(role_skills)))
    uv   = np.array([[user_skills.get(s, 0) for s in keys]], dtype=float)
    rv   = np.array([[role_skills.get(s, 0) for s in keys]], dtype=float)
    score = float(cosine_similarity(uv, rv)[0][0]) * 100
    gaps, strengths = [], []
    for s in role_skills:
        u, r = user_skills.get(s, 0), role_skills[s]
        if u < r:
            gaps.append({"skill": s, "user_level": u, "required": r, "deficit": r - u})
        else:
            strengths.append({"skill": s, "user_level": u, "required": r})
    gaps.sort(key=lambda x: x["deficit"], reverse=True)
    label = "Job Ready 🎉" if score >= 75 else "Almost There 💪" if score >= 50 else "Keep Growing 🌱"
    return {"score": round(score, 2), "gaps": gaps, "strengths": strengths, "label": label}

def fmt_assessment(r):
    d = dict(r)
    d["skills"]    = json.loads(d.pop("skills_json"))
    d["gaps"]      = json.loads(d.pop("gaps_json")      or "[]")
    d["strengths"] = json.loads(d.pop("strengths_json") or "[]")
    # remove password if somehow present
    d.pop("password", None)
    return d

# ─────────────────────────────────────────────────────────
# AUTH ROUTES
# ─────────────────────────────────────────────────────────

@app.route("/api/auth/register", methods=["POST"])
def register():
    data  = request.get_json() or {}
    name  = sanitize(data.get("name", ""), 80)
    email = sanitize(data.get("email", ""), 120).lower()
    pw    = str(data.get("password", ""))
    role  = data.get("role", "learner")

    if not name:
        return jsonify({"error": "Name is required"}), 400
    if not re.match(r"^[\w\.\+\-]+@[\w\.\-]+\.\w{2,}$", email):
        return jsonify({"error": "Enter a valid email address"}), 400
    if len(pw) < 6:
        return jsonify({"error": "Password must be at least 6 characters"}), 400
    if role not in ("learner", "mentor"):
        return jsonify({"error": "Role must be 'learner' or 'mentor'"}), 400

    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO users (name, email, password, role) VALUES (?,?,?,?)",
            (name, email, hash_password(pw), role)
        )
        conn.commit()
        row   = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        token = create_token({"user_id": row["id"], "role": row["role"]})
        return jsonify({
            "token": token,
            "user": {"id": row["id"], "name": row["name"],
                     "email": row["email"], "role": row["role"]}
        }), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this email already exists"}), 409

@app.route("/api/auth/login", methods=["POST"])
def login():
    data  = request.get_json() or {}
    email = sanitize(data.get("email", ""), 120).lower()
    pw    = str(data.get("password", ""))

    if not email or not pw:
        return jsonify({"error": "Email and password are required"}), 400

    conn = get_db()
    row  = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()

    if not row or not check_password(pw, row["password"]):
        return jsonify({"error": "Invalid email or password"}), 401

    token = create_token({"user_id": row["id"], "role": row["role"]})
    return jsonify({
        "token": token,
        "user": {"id": row["id"], "name": row["name"],
                 "email": row["email"], "role": row["role"]}
    })

@app.route("/api/auth/me", methods=["GET"])
@login_required
def me():
    u = g.user
    return jsonify({"id": u["id"], "name": u["name"],
                    "email": u["email"], "role": u["role"]})

# ─────────────────────────────────────────────────────────
# CAREER ROLE ROUTES
# ─────────────────────────────────────────────────────────

@app.route("/api/roles", methods=["GET"])
def get_roles():
    conn = get_db()
    rows = conn.execute("SELECT * FROM career_roles ORDER BY role_name").fetchall()
    conn.close()
    return jsonify({"roles": [{
        "id": r["id"],
        "role_name": r["role_name"],
        "icon": ICON_MAP.get(r["icon"], r["icon"]),
        "color": r["color"],
        "skills": json.loads(r["skills_json"])
    } for r in rows]})

@app.route("/api/roles", methods=["POST"])
@role_required("admin")
def add_role():
    data      = request.get_json() or {}
    role_name = sanitize(data.get("role_name", ""), 80)
    icon      = sanitize(data.get("icon", "🎯"), 10)
    color     = sanitize(data.get("color", "#6C63FF"), 20)
    skills    = data.get("skills", {})
    if not role_name:
        return jsonify({"error": "role_name is required"}), 400
    ok, msg = validate_skills(skills)
    if not ok:
        return jsonify({"error": msg}), 400
    try:
        conn = get_db()
        conn.execute("INSERT INTO career_roles (role_name,icon,color,skills_json) VALUES (?,?,?,?)",
                     (role_name, icon, color, json.dumps(skills)))
        conn.commit(); conn.close()
        return jsonify({"message": f"'{role_name}' added"}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": f"'{role_name}' already exists"}), 409

@app.route("/api/roles/<int:rid>", methods=["PUT"])
@role_required("admin")
def update_role(rid):
    data   = request.get_json() or {}
    skills = data.get("skills", {})
    ok, msg = validate_skills(skills)
    if not ok:
        return jsonify({"error": msg}), 400
    conn = get_db()
    conn.execute("UPDATE career_roles SET skills_json=? WHERE id=?", (json.dumps(skills), rid))
    conn.commit(); conn.close()
    return jsonify({"message": "Updated"})

@app.route("/api/roles/<int:rid>", methods=["DELETE"])
@role_required("admin")
def delete_role(rid):
    conn = get_db()
    conn.execute("DELETE FROM career_roles WHERE id=?", (rid,))
    conn.commit(); conn.close()
    return jsonify({"message": "Deleted"})

# ─────────────────────────────────────────────────────────
# ASSESSMENT ROUTES
# ─────────────────────────────────────────────────────────

@app.route("/api/assess", methods=["POST"])
@role_required("learner")
def assess():
    data        = request.get_json() or {}
    target_role = sanitize(data.get("target_role", ""), 80)
    user_skills = data.get("skills", {})

    if not target_role:
        return jsonify({"error": "target_role is required"}), 400
    ok, msg = validate_skills(user_skills)
    if not ok:
        return jsonify({"error": msg}), 400

    conn = get_db()
    row  = conn.execute("SELECT skills_json FROM career_roles WHERE role_name=?", (target_role,)).fetchone()
    if not row:
        conn.close()
        return jsonify({"error": f"Role '{target_role}' not found"}), 404

    result = compute_readiness(user_skills, json.loads(row["skills_json"]))
    conn.execute(
        """INSERT INTO assessments
           (user_id, target_role, skills_json, readiness_score, gaps_json, strengths_json)
           VALUES (?,?,?,?,?,?)""",
        (g.user["id"], target_role, json.dumps(user_skills), result["score"],
         json.dumps(result["gaps"]), json.dumps(result["strengths"]))
    )
    conn.commit(); conn.close()
    return jsonify(result)

@app.route("/api/assessments/mine", methods=["GET"])
@role_required("learner")
def my_assessments():
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM assessments WHERE user_id=? ORDER BY created_at DESC", (g.user["id"],)
    ).fetchall()
    conn.close()
    return jsonify({"assessments": [fmt_assessment(r) for r in rows]})

@app.route("/api/assessments", methods=["GET"])
@role_required("mentor", "admin")
def all_assessments():
    conn = get_db()
    rows = conn.execute(
        """SELECT a.*, u.name AS user_name, u.email AS user_email
           FROM assessments a
           JOIN users u ON a.user_id = u.id
           ORDER BY a.created_at DESC LIMIT 100"""
    ).fetchall()
    conn.close()
    return jsonify({"assessments": [fmt_assessment(r) for r in rows]})

# ─────────────────────────────────────────────────────────
# STATS (mentor + admin)
# ─────────────────────────────────────────────────────────

@app.route("/api/stats", methods=["GET"])
@role_required("mentor", "admin")
def stats():
    conn   = get_db()
    total  = conn.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]
    avg    = conn.execute("SELECT AVG(readiness_score) FROM assessments").fetchone()[0]
    dist   = conn.execute(
        "SELECT target_role, COUNT(*) c FROM assessments GROUP BY target_role ORDER BY c DESC"
    ).fetchall()
    ucounts = conn.execute(
        "SELECT role, COUNT(*) c FROM users GROUP BY role"
    ).fetchall()
    conn.close()
    return jsonify({
        "total_assessments": total,
        "average_score": round(avg, 2) if avg else 0,
        "role_distribution": [{"role": r["target_role"], "count": r["c"]} for r in dist],
        "user_counts": {r["role"]: r["c"] for r in ucounts}
    })

# ─────────────────────────────────────────────────────────
# ADMIN — USER MANAGEMENT
# ─────────────────────────────────────────────────────────

@app.route("/api/admin/users", methods=["GET"])
@role_required("admin")
def list_users():
    conn = get_db()
    rows = conn.execute(
        "SELECT id, name, email, role, created_at FROM users ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return jsonify({"users": [dict(r) for r in rows]})

@app.route("/api/admin/users/<int:uid>", methods=["DELETE"])
@role_required("admin")
def delete_user(uid):
    if uid == g.user["id"]:
        return jsonify({"error": "You cannot delete your own account"}), 400
    conn = get_db()
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    conn.commit(); conn.close()
    return jsonify({"message": "User deleted"})

# ─────────────────────────────────────────────────────────
# AI INSIGHTS  (proxied server-side so API key stays safe)
# ─────────────────────────────────────────────────────────

@app.route("/api/ai-insights", methods=["POST"])
@role_required("learner")
def ai_insights():
    import urllib.request
    data        = request.get_json() or {}
    target_role = sanitize(data.get("target_role", ""), 80)
    score       = data.get("score", 0)
    gaps        = data.get("gaps", [])[:5]
    strengths   = data.get("strengths", [])[:4]

    if not target_role:
        return jsonify({"error": "target_role required"}), 400

    gap_text = ", ".join(
        f"{g['skill']} (has {g['user_level']}, needs {g['required']})" for g in gaps
    ) or "none"
    strength_text = ", ".join(s["skill"] for s in strengths) or "none"

    prompt = (
        f"You are an expert career advisor. A student wants to become a {target_role}.\n"
        f"Career readiness score: {score}%.\n"
        f"Top skill gaps: {gap_text}.\n"
        f"Strengths: {strength_text}.\n"
        f"Give exactly 3 specific, actionable, encouraging recommendations to improve their readiness. "
        f"Format as numbered points (1. 2. 3.) with concrete next steps like course names, "
        f"project ideas, or platforms. Keep it under 220 words total."
    )

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        # Fallback: generate useful static advice based on top gap
        top = gaps[0]["skill"] if gaps else "your weakest skill"
        return jsonify({"text": (
            f"1. Focus on **{top}** first — build a small hands-on project that uses it "
            f"directly so you can add it to your portfolio.\n\n"
            f"2. Take a structured online course on your top 2 gaps via Coursera, Udemy, "
            f"or freeCodeCamp to fill foundational knowledge quickly.\n\n"
            f"3. Showcase your strengths ({strength_text}) on GitHub or LinkedIn so "
            f"recruiters can see your existing abilities while you close the gaps."
        )})

    try:
        body = json.dumps({
            "model": "claude-sonnet-4-20250514",
            "max_tokens": 400,
            "messages": [{"role": "user", "content": prompt}]
        }).encode()
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            }
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = json.loads(resp.read())
            text = result["content"][0]["text"]
            return jsonify({"text": text})
    except Exception as e:
        top = gaps[0]["skill"] if gaps else "your weakest area"
        return jsonify({"text": (
            f"1. Prioritise **{top}** — dedicate 30 minutes daily for the next 2 weeks "
            f"with hands-on practice.\n\n"
            f"2. Use structured resources (Coursera / Udemy / official docs) to close "
            f"your top skill gaps systematically.\n\n"
            f"3. Build a small portfolio project that demonstrates your strengths "
            f"({strength_text}) to employers."
        )})

# ─────────────────────────────────────────────────────────
# UTILITY
# ─────────────────────────────────────────────────────────

@app.route("/api/health")
def health():
    return jsonify({"status": "ok", "time": datetime.utcnow().isoformat()})

@app.route("/")
def root():
    return jsonify({"app": "SkillMapper AI API", "status": "running"})

# ─────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n🎯  SkillMapper AI — Backend starting...")
    init_db()
    print("✅  Database ready")
    print("🚀  API: http://localhost:5000")
    print("👤  Admin: admin@skillmapper.com / admin123\n")
    app.run(debug=True, port=5000)
