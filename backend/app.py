from datetime import datetime, date, time, timedelta
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, abort
from flask_login import current_user, login_user, logout_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from config import Config
from extensions import db, login_manager, socketio
from models import User, Patient, Doctor, Department, Appointment, Token, ConsultationHistory

app = Flask(__name__, template_folder='../frontend/templates', static_folder='../frontend/static')
app.config.from_object(Config)
db.init_app(app)
login_manager.init_app(app)
login_manager.login_view = 'login'
socketio.init_app(app, async_mode='threading')

@login_manager.user_loader
def load_user(user_id): return db.session.get(User, int(user_id))

def roles(*allowed):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in allowed: abort(403)
            return fn(*args, **kwargs)
        return wrapped
    return decorator

def doctor_for_user():
    doctor = Doctor.query.filter_by(user_id=current_user.id).first()
    if not doctor: abort(403)
    return doctor

def token_data(t):
    return {'id': t.id, 'number': t.label, 'status': t.status, 'position': t.queue_position,
            'patient': t.appointment.patient.user.name, 'time': t.appointment.appointment_time.strftime('%I:%M %p'),
            'doctor': t.appointment.doctor.user.name, 'department': t.appointment.doctor.department.name,
            'date': t.token_date.isoformat(), 'wait_minutes': max(0, (t.queue_position - 1) * t.appointment.doctor.consultation_minutes)}

def emit_queue(doctor_id, day):
    queue = Token.query.filter_by(doctor_id=doctor_id, token_date=day).order_by(Token.number).all()
    socketio.emit('queue_update', {'doctor_id': doctor_id, 'date': day.isoformat(), 'tokens': [token_data(t) for t in queue]}, to=f'queue-{doctor_id}-{day.isoformat()}')

def rebalance(doctor_id, day):
    rows = Token.query.filter_by(doctor_id=doctor_id, token_date=day).order_by(Token.number).all()
    position = 0
    for token in rows:
        if token.status in ('Waiting', 'Called', 'In Consultation'):
            position += 1
            token.queue_position = position
        else:
            token.queue_position = 0

def log_action(token, action, note=None):
    db.session.add(ConsultationHistory(token_id=token.id, action=action, note=note, actor_user_id=current_user.id))

@app.get('/')
def index():
    if current_user.is_authenticated: return redirect(url_for('dashboard'))
    return render_template('index.html', departments=Department.query.order_by(Department.name).all())

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name, email, password = request.form.get('name','').strip(), request.form.get('email','').strip().lower(), request.form.get('password','')
        if len(name) < 2 or '@' not in email or len(password) < 8:
            flash('Enter a name, valid email, and password with at least 8 characters.', 'danger')
        elif User.query.filter_by(email=email).first(): flash('An account with that email already exists.', 'warning')
        else:
            user = User(name=name, email=email, role='patient'); user.set_password(password); db.session.add(user); db.session.flush()
            db.session.add(Patient(user_id=user.id, phone=request.form.get('phone','').strip() or None))
            db.session.commit(); login_user(user); return redirect(url_for('dashboard'))
    return render_template('auth.html', mode='register')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email','').strip().lower(); role = request.form.get('role','patient')
        user = User.query.filter_by(email=email, role=role, active=True).first()
        if user and user.check_password(request.form.get('password','')):
            login_user(user); return redirect(url_for('dashboard'))
        flash('Email, password, or selected account type is incorrect.', 'danger')
    return render_template('auth.html', mode='login')

@app.post('/logout')
@login_required
def logout(): logout_user(); return redirect(url_for('index'))

@app.get('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'admin':
        today = date.today()
        stats = {'patients': Patient.query.count(), 'doctors': Doctor.query.count(), 'today': Appointment.query.filter_by(appointment_date=today).count(),
                 'waiting': Token.query.filter_by(token_date=today, status='Waiting').count(), 'consulting': Token.query.filter_by(token_date=today, status='In Consultation').count(),
                 'completed': Token.query.filter_by(token_date=today, status='Completed').count(), 'cancelled': Token.query.filter_by(token_date=today, status='Cancelled').count()}
        appointments = Appointment.query.filter_by(appointment_date=today).order_by(Appointment.appointment_time).all()
        return render_template('admin.html', stats=stats, appointments=appointments, doctors=Doctor.query.all(), departments=Department.query.all())
    if current_user.role == 'doctor':
        doctor = doctor_for_user(); tokens = Token.query.filter_by(doctor_id=doctor.id, token_date=date.today()).order_by(Token.number).all()
        return render_template('doctor.html', doctor=doctor, tokens=tokens)
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    appointments = Appointment.query.filter_by(patient_id=patient.id).order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc()).all()
    return render_template('patient.html', patient=patient, appointments=appointments, doctors=Doctor.query.filter_by(is_available=True).all(), departments=Department.query.all())

@app.post('/appointments/book')
@roles('patient')
def book_appointment():
    doctor = db.session.get(Doctor, request.form.get('doctor_id', type=int)); patient = Patient.query.filter_by(user_id=current_user.id).first()
    try:
        day = date.fromisoformat(request.form.get('date','')); slot = time.fromisoformat(request.form.get('time',''))
    except ValueError:
        flash('Choose a valid date and time.', 'danger'); return redirect(url_for('dashboard'))
    if not doctor or not doctor.is_available or day < date.today() or slot < doctor.available_from or slot >= doctor.available_to:
        flash('That doctor or appointment time is unavailable.', 'danger'); return redirect(url_for('dashboard'))
    if Appointment.query.filter_by(doctor_id=doctor.id, appointment_date=day, appointment_time=slot).join(Token).filter(Token.status != 'Cancelled').first():
        flash('That time slot has already been booked. Choose another time.', 'warning'); return redirect(url_for('dashboard'))
    appointment = Appointment(patient_id=patient.id, doctor_id=doctor.id, appointment_date=day, appointment_time=slot)
    db.session.add(appointment)
    try:
        db.session.flush()
        last = db.session.query(func.max(Token.number)).filter_by(doctor_id=doctor.id, token_date=day).scalar() or 0
        token = Token(appointment_id=appointment.id, doctor_id=doctor.id, token_date=day, number=last+1, label=f'T{last+1:03d}', status='Waiting', queue_position=last+1)
        db.session.add(token); db.session.flush(); log_action(token, 'Booked'); db.session.commit()
    except IntegrityError:
        db.session.rollback(); flash('That appointment was booked concurrently. Please try another slot.', 'warning'); return redirect(url_for('dashboard'))
    emit_queue(doctor.id, day); flash(f'Appointment confirmed. Your token is {token.label}.', 'success'); return redirect(url_for('dashboard'))

@app.post('/appointments/<int:appointment_id>/cancel')
@roles('patient')
def cancel_appointment(appointment_id):
    patient = Patient.query.filter_by(user_id=current_user.id).first()
    appointment = Appointment.query.filter_by(id=appointment_id, patient_id=patient.id).first_or_404(); token = appointment.token
    if token.status not in ('Waiting', 'Booked'): flash('This appointment can no longer be cancelled.', 'warning')
    else:
        token.status='Cancelled'; log_action(token, 'Cancelled'); rebalance(token.doctor_id, token.token_date); db.session.commit(); emit_queue(token.doctor_id, token.token_date); flash('Appointment cancelled.', 'success')
    return redirect(url_for('dashboard'))

def doctor_token(token_id):
    doctor = doctor_for_user(); token = Token.query.filter_by(id=token_id, doctor_id=doctor.id, token_date=date.today()).with_for_update().first_or_404()
    return doctor, token

@app.post('/doctor/queue/<int:token_id>/<action>')
@roles('doctor','admin')
def queue_action(token_id, action):
    if current_user.role == 'doctor': doctor, token = doctor_token(token_id)
    else:
        token = Token.query.filter_by(id=token_id, token_date=date.today()).with_for_update().first_or_404(); doctor = db.session.get(Doctor, token.doctor_id)
    active = Token.query.filter_by(doctor_id=doctor.id, token_date=token.token_date, status='In Consultation').first()
    called = Token.query.filter_by(doctor_id=doctor.id, token_date=token.token_date, status='Called').first()
    if action == 'call':
        next_token = Token.query.filter_by(doctor_id=doctor.id, token_date=token.token_date, status='Waiting').order_by(Token.number).with_for_update().first()
        if active or called: flash('Finish or start the current called patient before calling another.', 'warning')
        elif not next_token: flash('No waiting patients.', 'info')
        else: next_token.status='Called'; log_action(next_token, 'Called'); flash(f'{next_token.label} has been called.', 'success')
    elif action == 'start':
        if token.status != 'Called' or active: flash('Only the called patient can start, and only one consultation can be active.', 'danger')
        else: token.status='In Consultation'; log_action(token, 'In Consultation'); flash(f'Consultation started for {token.label}.', 'success')
    elif action == 'complete':
        if token.status != 'In Consultation': flash('Only an active consultation can be completed.', 'danger')
        else:
            token.status='Completed'; log_action(token, 'Completed'); rebalance(doctor.id, token.token_date)
            next_token = Token.query.filter_by(doctor_id=doctor.id, token_date=token.token_date, status='Waiting').order_by(Token.number).with_for_update().first()
            if next_token: next_token.status='Called'; log_action(next_token, 'Called')
            flash(f'{token.label} completed; next patient called automatically.', 'success')
    elif action == 'skip':
        if token.status not in ('Waiting','Called'): flash('This patient cannot be skipped now.', 'danger')
        else: token.status='Skipped'; log_action(token, 'Skipped'); rebalance(doctor.id, token.token_date); flash(f'{token.label} skipped.', 'success')
    else: abort(400)
    db.session.commit(); emit_queue(doctor.id, token.token_date); return redirect(url_for('dashboard'))

@app.post('/doctor/availability')
@roles('doctor')
def set_availability():
    doctor = doctor_for_user(); doctor.is_available = request.form.get('available') == 'true'
    try:
        doctor.available_from = time.fromisoformat(request.form.get('from','09:00')); doctor.available_to = time.fromisoformat(request.form.get('to','17:00'))
        if doctor.available_to <= doctor.available_from: raise ValueError()
    except ValueError: flash('Availability times are invalid.', 'danger'); return redirect(url_for('dashboard'))
    db.session.commit(); flash('Availability updated.', 'success'); return redirect(url_for('dashboard'))

@app.post('/admin/doctors')
@roles('admin')
def add_doctor():
    name=request.form.get('name','').strip(); email=request.form.get('email','').strip().lower(); password=request.form.get('password',''); dept=db.session.get(Department,request.form.get('department_id',type=int))
    if not name or not dept or len(password)<8 or User.query.filter_by(email=email).first(): flash('Check doctor details, department, unique email, and password length (8+).','danger')
    else:
        user=User(name=name,email=email,role='doctor'); user.set_password(password); db.session.add(user); db.session.flush()
        db.session.add(Doctor(user_id=user.id,department_id=dept.id,specialization=request.form.get('specialization','General').strip() or 'General')); db.session.commit(); flash('Doctor account created.','success')
    return redirect(url_for('dashboard'))

@app.post('/admin/departments')
@roles('admin')
def add_department():
    name=request.form.get('name','').strip()
    if name and not Department.query.filter_by(name=name).first(): db.session.add(Department(name=name)); db.session.commit(); flash('Department added.','success')
    else: flash('Enter a unique department name.','warning')
    return redirect(url_for('dashboard'))

@app.get('/queue/<int:doctor_id>')
def live_queue(doctor_id):
    doctor=db.session.get(Doctor,doctor_id)
    if not doctor: abort(404)
    tokens=Token.query.filter_by(doctor_id=doctor_id,token_date=date.today()).order_by(Token.number).all()
    return render_template('queue.html',doctor=doctor,tokens=tokens)

@app.get('/api/queue/<int:doctor_id>')
def queue_api(doctor_id):
    tokens=Token.query.filter_by(doctor_id=doctor_id,token_date=date.today()).order_by(Token.number).all()
    return jsonify({'tokens':[token_data(t) for t in tokens]})

@app.get('/api/doctors')
def doctors_api():
    return jsonify([{'id':d.id,'name':d.user.name,'specialization':d.specialization,'department':d.department.name,'available':d.is_available,'from':d.available_from.strftime('%H:%M'),'to':d.available_to.strftime('%H:%M')} for d in Doctor.query.all()])

@socketio.on('join_queue')
def join_queue(data):
    from flask_socketio import join_room
    doctor_id=int(data.get('doctor_id',0)); day=data.get('date',date.today().isoformat()); join_room(f'queue-{doctor_id}-{day}')

@app.cli.command('init-db')
def init_db():
    """Create schema and a few departments. Set ADMIN_EMAIL and ADMIN_PASSWORD for initial admin."""
    db.create_all()
    for name in ['Cardiology','Dermatology','General Medicine','Pediatrics']:
        if not Department.query.filter_by(name=name).first(): db.session.add(Department(name=name))
    email=app.config.get('ADMIN_EMAIL') or __import__('os').getenv('ADMIN_EMAIL'); password=__import__('os').getenv('ADMIN_PASSWORD')
    if email and password and not User.query.filter_by(email=email).first():
        user=User(name='System Administrator',email=email,role='admin'); user.set_password(password); db.session.add(user)
    db.session.commit(); print('Database initialized. Configure ADMIN_EMAIL and ADMIN_PASSWORD to create an admin login.')

@app.errorhandler(403)
def forbidden(_): return render_template('error.html', code=403, message='You do not have permission to access this page.'), 403

if __name__ == '__main__':
    with app.app_context(): db.create_all()
    socketio.run(app, host='0.0.0.0', port=int(__import__('os').getenv('PORT',5000)), debug=False)
