
# V5 Attendance tracker

A dark-themed, mobile-friendly attendance tracker for colleges. Users update their daily attendance lecture-wise; dashboards show a GitHub-style heatmap, two-week 6×14 lecture grid, day-wise & lecture-wise percentages, streaks, and more. Everyone can see everyone’s stats (leaderboard). Admin owns all rights: manage users, approve, update anyone’s attendance, force password resets, and remove users.

> Default admin: **admin@gmail.com** / **admin123**

## Features checklist

- ✅ Personal attendance tracker — status per lecture (Present / Absent / Holiday / Exam)
- ✅ Dashboard with GitHub-style monthly heatmap (green gradient by # lectures attended)
- ✅ Day-wise % (any lecture present counts as day present) **and** lecture-wise %
- ✅ Longest present/absent streaks; counts of days with 6/4/2 lectures
- ✅ Weekly view: 6 rows × 14 columns grid for the last 14 days
- ✅ Day-of-week bar chart to show which day you attend most
- ✅ Sundays auto-marked as Holiday (purple)
- ✅ Everyone’s attendance visible to everyone (Leaderboard & comparison)
- ✅ Admin-only account creation; request link opens email to admin
- ✅ Admin can approve/remove users, update anyone’s attendance, force or approve password resets
- ✅ Users can request password reset; after admin approval, they are forced to set a new password
- ✅ Mobile-friendly dark UI (TailwindCSS CDN + Chart.js)

> Color system: **green** = present (gradient 1–6), **red** = absent (0), **purple** = holiday (incl. Sundays), **yellow** = exam.

---

## Run locally (Windows / macOS / Linux)

1. **Install Python 3.10+** and **pip**.
2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS/Linux
   source .venv/bin/activate
   ```
3. **Install dependencies**:
   ```bash
   pip install flask werkzeug
   ```
4. **Start the app**:
   ```bash
   python app.py
   ```
5. Open your browser at **http://localhost:5000**.

The first run creates the SQLite database `v5_attendance.db` and seeds the admin account.

> **Security note:** Change the `FLASK_SECRET_KEY` env var in production:
> ```bash
> export FLASK_SECRET_KEY="a-very-long-random-secret"
> ```

---

## Admin setup & usage

- Login as **admin@gmail.com / admin123**.
- **Add users** from the Admin page with Name, PEN/ID, Email, Class, Year. A temp password is shown — share it with the user.
- Users are created as **approved** but with **force new password** on first login.
- You can:
  - Approve pending users (if you ever set people to pending manually).
  - **Force password reset** (user will be redirected to “Set new password” next login).
  - See and **approve reset requests**.
  - **Edit attendance** for *any* user and *any* date.
  - **Remove** users (approved or pending).

---

## Usage notes

- **Sundays** are automatically saved as **Holiday** (all 6 lectures).
- **Day-wise %** counts a day as present if the user attended **≥1** lecture.
- **Lecture-wise %** = present lectures / scheduled lectures (holidays & exams are excluded from the denominator).
- The **Monthly heatmap** shows a gradient of green (1–6 presents). Red indicates all-absent working days.
- The **Weekly 6×14 grid** shows per-lecture status for the last 14 days.
- Everyone can view everyone’s percentages on the **Compare** page.

---

## Deploy (Render)

1. Create a free account at Render.com.
2. **New → Web Service**, connect your repo (or upload).
3. **Runtime**: Python 3.10+
4. **Build command**: `pip install -r requirements.txt || pip install flask werkzeug`
5. **Start command**: `python app.py`
6. Add env var **FLASK_SECRET_KEY** to a long random string.
7. Click **Deploy**.

> SQLite works fine on a single-instance service. If you scale to multiple instances, migrate to Postgres and replace the `sqlite3` usage with SQLAlchemy + Postgres connection.

---

## Deploy (Railway)

1. Create a project at Railway.app → **Deploy from GitHub** (or upload).
2. Add a **Service** with Python.
3. **Start command**: `python app.py`
4. Add env var **FLASK_SECRET_KEY**.
5. Deploy.

---

## Folder structure

```
V5AttendanceTracker/
├─ app.py
├─ v5_attendance.db           # auto-created on first run
├─ templates/
│  ├─ base.html
│  ├─ login.html
│  ├─ dashboard.html
│  ├─ attendance_update.html
│  ├─ profile.html
│  ├─ compare.html
│  ├─ signup_info.html
│  └─ admin.html
└─ static/
   └─ styles.css
```

---

## Customization ideas

- Add date range pickers for custom reports/exports (CSV).
- Add subject-wise (course-wise) tagging per lecture.
- Add optional privacy toggles if you later want to hide peer data.
- Replace SQLite with PostgreSQL for multi-instance deployment.
- Add OTP email flow (requires a mail provider); currently we use admin-mediated resets.

---

## License

MIT — use freely with your friends.
