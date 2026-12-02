# Smart Hospital Online Appointment & Queue Management

A responsive Flask application for patient appointment booking, doctor queues, live waiting-room displays, and admin oversight.

## Requirements
- Python 3.10+
- SQLite for a quick local start, or MySQL 8+

## Run locally
```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY='replace-with-a-long-random-secret'
export ADMIN_EMAIL='admin@example.com'
export ADMIN_PASSWORD='change-this-admin-password'
flask --app app init-db
python app.py
```
Open http://127.0.0.1:5000. `init-db` seeds Cardiology, Dermatology, General Medicine, and Pediatrics, and creates the admin account from the environment settings. Admin, doctor, and patient all use the same sign-in page with role selection; patients can register themselves, while admins create doctor accounts in the dashboard.

## MySQL configuration
Create the database with `mysql < database/hospital.sql`, then set the SQLAlchemy URL before starting Flask:
```bash
export DATABASE_URL='mysql+pymysql://hospital_user:password@localhost/hospital_queue?charset=utf8mb4'
```
The application creates/updates its schema from the SQLAlchemy models on `init-db`. Keep credentials and `SECRET_KEY` out of source control.

## Features and flow
- Separate role-protected admin, doctor, and patient dashboards; hashed passwords and session cookies.
- Patient bookings create date-and-doctor-scoped tokens (`T001`, `T002`, …), with a unique database constraint.
- Appointment time slot uniqueness, patient-owned cancellation, queue position updates, doctor-only queue actions, and a consultation history audit trail.
- Doctor queue controls: call next, start, complete (automatically calls the next waiting patient), and skip. Only a called token may start; active consultation and called-patient checks prevent advancing concurrent queue state.
- Live queue display at `/queue/<doctor_id>`, updated by Socket.IO events and a 10-second polling fallback.
- Admin overview, daily appointment list, doctor and department creation, and live queue links.

## Data model
`users`, `patients`, `doctors`, `departments`, `appointments`, `tokens`, and `consultation_history` form the relational schema. Tokens are the ordered queue records; history rows record each state transition. See `database/hospital.sql` and `backend/models.py`.

## Important production notes
The local demo does not include email verification, password reset, CSRF tokens, rate limiting, or deployment-grade audit/backup controls. Add these and serve behind HTTPS before production. For multiple concurrent workers, use MySQL and a Socket.IO message queue (such as Redis); use database transactions and row-level locking for queue operations. Do not expose admin-created initial credentials to patients.
