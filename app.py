
import os
import sqlite3
from datetime import datetime, date, timedelta
from pathlib import Path
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

APP_NAME = "V5 Attendance tracker"
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "v5_attendance.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            pen_id TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            class TEXT,
            year INTEGER,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'user',
            approved INTEGER DEFAULT 0,
            require_password_reset INTEGER DEFAULT 0,
            reset_requested_at TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            day TEXT NOT NULL,       -- ISO date YYYY-MM-DD
            lecture_no INTEGER NOT NULL, -- 1..6
            status TEXT NOT NULL,    -- 'present' | 'absent' | 'holiday' | 'exam'
            UNIQUE(user_id, day, lecture_no),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)
    conn.commit()

    # Seed admin account
    c.execute("SELECT id FROM users WHERE email = ?", ("admin@gmail.com",))
    if c.fetchone() is None:
        pwd = generate_password_hash("admin123")
        c.execute("""
            INSERT INTO users(name, pen_id, email, class, year, password_hash, role, approved)
            VALUES (?, ?, ?, ?, ?, ?, 'admin', 1)
        """, ("Administrator", "ADMIN", "admin@gmail.com", "Admin", 0, pwd))
        conn.commit()
    conn.close()

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return wrapper

def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        if session.get('role') != 'admin':
            abort(403)
        return f(*args, **kwargs)
    return wrapper

def weekday_name(d: date):
    return d.strftime("%A")

def is_sunday(d: date):
    return d.weekday() == 6  # Sunday

def parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()

def date_range(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)

def get_user(user_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return row

def get_user_by_email(email):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    return row

def save_attendance(user_id, day: date, statuses):
    """statuses: dict lecture_no -> status"""
    conn = get_db()
    c = conn.cursor()

    # Auto Sunday as holiday regardless of input
    if is_sunday(day):
        statuses = {i: 'holiday' for i in range(1,7)}

    for lec_no, st in statuses.items():
        c.execute("""
            INSERT INTO attendance(user_id, day, lecture_no, status)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, day, lecture_no) DO UPDATE SET status=excluded.status
        """, (user_id, day.isoformat(), lec_no, st))
    conn.commit()
    conn.close()

def get_day_attendance(user_id, day: date):
    conn = get_db()
    rows = conn.execute("""
        SELECT lecture_no, status FROM attendance
        WHERE user_id=? AND day=?
        ORDER BY lecture_no
    """, (user_id, day.isoformat())).fetchall()
    conn.close()

    # If Sunday and no data, return holidays
    if not rows and is_sunday(day):
        return [(i, 'holiday') for i in range(1,7)]
    # Default fill missing lectures as 'absent' for working days to allow % calc
    if len(rows) < 6 and not is_sunday(day):
        existing = {r['lecture_no']: r['status'] for r in rows}
        return [(i, existing.get(i, 'absent')) for i in range(1,7)]
    return [(r['lecture_no'], r['status']) for r in rows]

def summarize_day(lecture_statuses):
    """Return (#present, #absent, #holiday, #exam)"""
    counts = {'present':0,'absent':0,'holiday':0,'exam':0}
    for _, st in lecture_statuses:
        counts[st] = counts.get(st,0)+1
    return counts

def compute_stats(user_id, start_date: date, end_date: date):
    # Aggregate between dates inclusive
    days = []
    for d in date_range(start_date, end_date):
        # Exclude Sunday from "working days" denominator but still show in heatmaps as holiday
        if is_sunday(d):
            days.append({'date': d, 'working': False, 'present_lectures':0, 'absent_lectures':0, 'holiday_lectures':6, 'exam_lectures':0})
            continue
        lec = get_day_attendance(user_id, d)
        counts = summarize_day(lec)
        present_lectures = counts['present']
        absent_lectures = counts['absent']
        holiday_lectures = counts['holiday']
        exam_lectures = counts['exam']
        # Scheduled lectures exclude holiday + exam
        scheduled = 6 - holiday_lectures - exam_lectures
        day_present = 1 if present_lectures > 0 else 0
        days.append({
            'date': d,
            'working': True,
            'present_lectures': present_lectures,
            'absent_lectures': absent_lectures,
            'holiday_lectures': holiday_lectures,
            'exam_lectures': exam_lectures,
            'scheduled': scheduled,
            'day_present': day_present
        })

    # Day-wise denominator (working days)
    working_days = [x for x in days if x.get('working')]
    day_present_count = sum(x['day_present'] for x in working_days)
    day_den = len(working_days) if working_days else 0
    day_percent = round((day_present_count / day_den * 100), 2) if day_den else 0.0

    # Lecture-wise denominator (scheduled lectures only)
    total_present_lectures = sum(x['present_lectures'] for x in working_days)
    total_scheduled = sum(x['scheduled'] for x in working_days)
    lecture_percent = round((total_present_lectures / total_scheduled * 100), 2) if total_scheduled else 0.0

    # Streaks (present & absent) over working days
    longest_present_streak = 0
    current_present_streak = 0
    longest_absent_streak = 0
    current_absent_streak = 0
    for x in working_days:
        if x['day_present'] == 1:
            current_present_streak += 1
            longest_present_streak = max(longest_present_streak, current_present_streak)
            current_absent_streak = 0
        else:
            current_absent_streak += 1
            longest_absent_streak = max(longest_absent_streak, current_absent_streak)
            current_present_streak = 0

    # Days attended exactly N lectures
    days_n = {2:0,4:0,6:0}
    for x in working_days:
        if x['present_lectures'] in days_n:
            days_n[x['present_lectures']] += 1

    # Day-of-week counts (Mon..Sat) for "days present"
    dow_counts = {i:0 for i in range(6)}  # 0=Mon..5=Sat
    for x in working_days:
        if x['day_present'] == 1:
            dow = x['date'].weekday()  # 0..5
            if dow <= 5:
                dow_counts[dow] += 1

    return {
        'days': days,
        'day_present_count': day_present_count,
        'day_den': day_den,
        'day_percent': day_percent,
        'total_present_lectures': total_present_lectures,
        'total_scheduled': total_scheduled,
        'lecture_percent': lecture_percent,
        'longest_present_streak': longest_present_streak,
        'longest_absent_streak': longest_absent_streak,
        'days_exact': days_n,
        'dow_counts': dow_counts
    }

def summary_for_heatmap(days_list):
    """Return a list of dicts per day to render GitHub-style heatmap
    Colors:
       - Green gradient for present intensity 1..6
       - Red for 0 (all absent) on working day
       - Purple for holiday (Sunday or set)
       - Yellow for exam (any lecture exam & no present)
       - If mixed present + exam/holiday, gradient based on present
    """
    out = []
    for x in days_list:
        d = x['date']
        if not x.get('working'):
            color = 'purple'  # Sunday holiday
            present = 0
        else:
            present = x['present_lectures']
            if present == 0 and x['scheduled'] > 0:
                color = 'red'
            elif present > 0:
                # gradient key by number
                color = f"green-{present}"
            else:
                # no scheduled (holiday/exam day)
                if x['holiday_lectures'] == 6:
                    color = 'purple'
                else:
                    color = 'yellow'
        out.append({'date': d.isoformat(), 'present': present, 'color': color})
    return out

def get_all_users():
    conn = get_db()
    rows = conn.execute("SELECT * FROM users ORDER BY approved DESC, role DESC, name").fetchall()
    conn.close()
    return rows

def ensure_logged_user():
    if 'user_id' not in session:
        return None
    return get_user(session['user_id'])

# ---------------------- Flask app ----------------------

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "change-me-please")

@app.before_request
def bootstrap():
    init_db()

@app.context_processor
def inject_globals():
    return {'APP_NAME': APP_NAME}

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        user = get_user_by_email(email)
        if not user:
            flash("Invalid email or password.", "error")
            return render_template("login.html")
        if user["approved"] == 0:
            flash("Your account is pending admin approval.", "warning")
            return render_template("login.html")
        if not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("login.html")
        # Force password reset flow if flagged
        session['user_id'] = user['id']
        session['role'] = user['role']
        if user['require_password_reset'] == 1:
            return redirect(url_for("force_new_password"))
        return redirect(url_for("dashboard"))
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("login"))

@app.route("/force-new-password", methods=["GET","POST"])
@login_required
def force_new_password():
    user = ensure_logged_user()
    if request.method == "POST":
        p1 = request.form.get("password1","")
        p2 = request.form.get("password2","")
        if not p1 or p1 != p2 or len(p1) < 6:
            flash("Passwords must match and be at least 6 characters.", "error")
            return render_template("force_new_password.html")
        conn = get_db()
        conn.execute("UPDATE users SET password_hash=?, require_password_reset=0 WHERE id=?",
                     (generate_password_hash(p1), user['id']))
        conn.commit(); conn.close()
        flash("Password updated.", "success")
        return redirect(url_for("dashboard"))
    return render_template("force_new_password.html")

@app.route("/request-password-reset", methods=["POST"])
@login_required
def request_password_reset():
    user = ensure_logged_user()
    now = datetime.utcnow().isoformat()
    conn = get_db()
    conn.execute("UPDATE users SET reset_requested_at=? WHERE id=?", (now, user['id']))
    conn.commit(); conn.close()
    flash("Password reset requested. Admin will approve it.", "info")
    return redirect(url_for("profile"))

@app.route("/profile", methods=["GET","POST"])
@login_required
def profile():
    user = ensure_logged_user()
    if request.method == "POST":
        name = request.form.get("name","").strip()
        pen_id = request.form.get("pen_id","").strip()
        email = request.form.get("email","").strip().lower()
        _class = request.form.get("class","").strip()
        year = int(request.form.get("year","0") or 0)
        if not name or not pen_id or not email:
            flash("Name, PEN/ID, and Email are required.", "error")
            return render_template("profile.html", user=user)
        conn = get_db()
        try:
            conn.execute("""UPDATE users SET name=?, pen_id=?, email=?, class=?, year=? WHERE id=?""",
                         (name, pen_id, email, _class, year, user['id']))
            conn.commit()
            flash("Profile updated.", "success")
        except sqlite3.IntegrityError:
            flash("Email already in use.", "error")
        finally:
            conn.close()
        return redirect(url_for("profile"))
    return render_template("profile.html", user=user)

@app.route("/")
@login_required
def dashboard():
    user = ensure_logged_user()
    today = date.today()
    # Default to current month
    start = today.replace(day=1)
    # end of month
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = next_month - timedelta(days=1)

    stats = compute_stats(user['id'], start, end)
    heat = summary_for_heatmap(stats['days'])

    # Two-week (14-day) window for lecture grid
    last14_end = today
    last14_start = today - timedelta(days=13)
    grid_days = []
    for d in date_range(last14_start, last14_end):
        grid_days.append({
            'date': d,
            'lectures': get_day_attendance(user['id'], d)
        })

    return render_template("dashboard.html",
                           user=user,
                           start=start, end=end,
                           stats=stats, heat=heat,
                           grid_days=grid_days)

@app.route("/attendance/update", methods=["GET","POST"])
@login_required
def attendance_update():
    user = ensure_logged_user()
    if request.method == "POST":
        day_str = request.form.get("day")
        if not day_str:
            flash("Please select a date.", "error")
            return redirect(url_for("attendance_update"))
        d = parse_date(day_str)
        statuses = {}
        for i in range(1,7):
            statuses[i] = request.form.get(f"lec{i}", "absent")
        save_attendance(user['id'], d, statuses)
        flash(f"Attendance saved for {d.isoformat()}.", "success")
        return redirect(url_for("attendance_update", day=day_str))

    # GET
    day_str = request.args.get("day")
    d = parse_date(day_str) if day_str else date.today()
    lec = get_day_attendance(user['id'], d)
    return render_template("attendance_update.html", user=user, selected_day=d, lectures=lec, is_sunday=is_sunday(d))

# -------------------- Admin --------------------

@app.route("/admin")
@admin_required
def admin_home():
    users = get_all_users()
    pending = [u for u in users if u['approved']==0]
    approved = [u for u in users if u['approved']==1]
    return render_template("admin.html", users=users, pending=pending, approved=approved)

@app.route("/admin/add-user", methods=["POST"])
@admin_required
def admin_add_user():
    name = request.form.get("name","").strip()
    pen_id = request.form.get("pen_id","").strip()
    email = request.form.get("email","").strip().lower()
    _class = request.form.get("class","").strip()
    year = int(request.form.get("year","0") or 0)
    temp_password = request.form.get("temp_password","").strip() or "temp" + str(random.randint(1000,9999))
    if not name or not pen_id or not email:
        flash("Name, PEN/ID, and Email are required.", "error")
        return redirect(url_for("admin_home"))
    conn = get_db()
    try:
        conn.execute("""
            INSERT INTO users(name, pen_id, email, class, year, password_hash, role, approved, require_password_reset)
            VALUES (?, ?, ?, ?, ?, ?, 'user', 1, 1)
        """, (name, pen_id, email, _class, year, generate_password_hash(temp_password)))
        conn.commit()
        flash(f"User created. Temporary password for {email}: {temp_password}", "success")
    except sqlite3.IntegrityError:
        flash("Email already exists.", "error")
    finally:
        conn.close()
    return redirect(url_for("admin_home"))

@app.route("/admin/approve-user/<int:user_id>", methods=["POST"])
@admin_required
def admin_approve_user(user_id):
    conn = get_db()
    conn.execute("UPDATE users SET approved=1 WHERE id=?", (user_id,))
    conn.commit(); conn.close()
    flash("User approved.", "success")
    return redirect(url_for("admin_home"))

@app.route("/admin/delete-user/<int:user_id>", methods=["POST"])
@admin_required
def admin_delete_user(user_id):
    conn = get_db()
    conn.execute("DELETE FROM users WHERE id=?", (user_id,))
    conn.commit(); conn.close()
    flash("User removed.", "info")
    return redirect(url_for("admin_home"))

@app.route("/admin/force-reset/<int:user_id>", methods=["POST"])
@admin_required
def admin_force_reset(user_id):
    conn = get_db()
    conn.execute("UPDATE users SET require_password_reset=1, reset_requested_at=NULL WHERE id=?", (user_id,))
    conn.commit(); conn.close()
    flash("Password reset enforced. The user will be asked to set a new password at next login.", "success")
    return redirect(url_for("admin_home"))

@app.route("/admin/approve-reset/<int:user_id>", methods=["POST"])
@admin_required
def admin_approve_reset(user_id):
    conn = get_db()
    conn.execute("UPDATE users SET require_password_reset=1, reset_requested_at=NULL WHERE id=?", (user_id,))
    conn.commit(); conn.close()
    flash("User's password reset request approved.", "success")
    return redirect(url_for("admin_home"))

@app.route("/admin/attendance/<int:user_id>")
@admin_required
def admin_edit_attendance(user_id):
    user = get_user(user_id)
    if not user:
        abort(404)
    day_str = request.args.get("day")
    d = parse_date(day_str) if day_str else date.today()
    lec = get_day_attendance(user['id'], d)
    return render_template("attendance_update.html", user=user, selected_day=d, lectures=lec, is_sunday=is_sunday(d), admin_edit=True)

@app.route("/admin/attendance/save/<int:user_id>", methods=["POST"])
@admin_required
def admin_save_attendance(user_id):
    day_str = request.form.get("day")
    d = parse_date(day_str)
    statuses = {}
    for i in range(1,7):
        statuses[i] = request.form.get(f"lec{i}", "absent")
    save_attendance(user_id, d, statuses)
    flash(f"Attendance saved for {d.isoformat()}.", "success")
    return redirect(url_for("admin_edit_attendance", user_id=user_id, day=day_str))

@app.route("/compare")
@login_required
def compare():
    # Everyone can see everyone's data
    today = date.today()
    start = today.replace(day=1)
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = next_month - timedelta(days=1)

    users = get_all_users()
    rows = []
    for u in users:
        if u['approved'] == 0:
            continue
        st = compute_stats(u['id'], start, end)
        rows.append({
            'id': u['id'],
            'name': u['name'],
            'email': u['email'],
            'class': u['class'],
            'year': u['year'],
            'day_percent': st['day_percent'],
            'lecture_percent': st['lecture_percent'],
            'present_days': st['day_present_count'],
            'present_lectures': st['total_present_lectures'],
            'den_days': st['day_den'],
            'den_lectures': st['total_scheduled']
        })
    # sort by lecture_percent then day_percent
    rows.sort(key=lambda x: (-x['lecture_percent'], -x['day_percent']))
    return render_template("compare.html", rows=rows)

# ---------- Utility JSON endpoints for charts ----------

@app.route("/api/dow_counts")
@login_required
def api_dow_counts():
    user = ensure_logged_user()
    today = date.today()
    start = today.replace(day=1)
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = next_month - timedelta(days=1)
    st = compute_stats(user['id'], start, end)
    # Return Mon..Sat counts
    labels = ["Mon","Tue","Wed","Thu","Fri","Sat"]
    data = [st['dow_counts'][i] for i in range(6)]
    return jsonify({'labels': labels, 'data': data})

# ------------- Landing / signup info -------------

@app.route("/signup")
def signup_info():
    # Only admin can create account; provide mailto link
    return render_template("signup_info.html")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
