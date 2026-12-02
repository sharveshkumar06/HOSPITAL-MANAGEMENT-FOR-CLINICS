from datetime import datetime, date, time
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    patient = db.relationship('Patient', back_populates='user', uselist=False, cascade='all, delete-orphan')
    doctor = db.relationship('Doctor', back_populates='user', uselist=False, cascade='all, delete-orphan')
    def set_password(self, password): self.password_hash = generate_password_hash(password)
    def check_password(self, password): return check_password_hash(self.password_hash, password)

class Department(db.Model):
    __tablename__ = 'departments'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text)
    doctors = db.relationship('Doctor', back_populates='department')

class Patient(db.Model):
    __tablename__ = 'patients'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    phone = db.Column(db.String(30))
    birth_date = db.Column(db.Date)
    user = db.relationship('User', back_populates='patient')
    appointments = db.relationship('Appointment', back_populates='patient')

class Doctor(db.Model):
    __tablename__ = 'doctors'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey('departments.id'), nullable=False)
    specialization = db.Column(db.String(120), nullable=False)
    consultation_minutes = db.Column(db.Integer, nullable=False, default=10)
    available_from = db.Column(db.Time, nullable=False, default=time(9, 0))
    available_to = db.Column(db.Time, nullable=False, default=time(17, 0))
    is_available = db.Column(db.Boolean, nullable=False, default=True)
    user = db.relationship('User', back_populates='doctor')
    department = db.relationship('Department', back_populates='doctors')
    appointments = db.relationship('Appointment', back_populates='doctor')

class Appointment(db.Model):
    __tablename__ = 'appointments'
    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('patients.id'), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=False, index=True)
    appointment_date = db.Column(db.Date, nullable=False, index=True)
    appointment_time = db.Column(db.Time, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    patient = db.relationship('Patient', back_populates='appointments')
    doctor = db.relationship('Doctor', back_populates='appointments')
    token = db.relationship('Token', back_populates='appointment', uselist=False, cascade='all, delete-orphan')
    __table_args__ = (db.UniqueConstraint('patient_id', 'doctor_id', 'appointment_date', 'appointment_time', name='uq_patient_doctor_slot'),)

class Token(db.Model):
    __tablename__ = 'tokens'
    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey('appointments.id', ondelete='CASCADE'), unique=True, nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey('doctors.id'), nullable=False, index=True)
    token_date = db.Column(db.Date, nullable=False, index=True)
    number = db.Column(db.Integer, nullable=False)
    label = db.Column(db.String(20), nullable=False)
    status = db.Column(db.String(24), nullable=False, default='Waiting', index=True)
    queue_position = db.Column(db.Integer, nullable=False)
    appointment = db.relationship('Appointment', back_populates='token')
    __table_args__ = (db.UniqueConstraint('doctor_id', 'token_date', 'number', name='uq_doctor_date_token'),)

class ConsultationHistory(db.Model):
    __tablename__ = 'consultation_history'
    id = db.Column(db.Integer, primary_key=True)
    token_id = db.Column(db.Integer, db.ForeignKey('tokens.id'), nullable=False, index=True)
    action = db.Column(db.String(30), nullable=False)
    note = db.Column(db.String(500))
    occurred_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    actor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    token = db.relationship('Token')

# Queue is represented by the ordered Tokens table. Every status change is audited in ConsultationHistory.
