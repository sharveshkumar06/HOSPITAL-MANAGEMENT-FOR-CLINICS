CREATE DATABASE IF NOT EXISTS hospital_queue CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE hospital_queue;

-- The Flask SQLAlchemy models in backend/models.py are the canonical schema and
-- create these tables when `flask --app app init-db` is run. This SQL reference
-- documents the relational structure for MySQL deployments.
CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(120) NOT NULL,
  email VARCHAR(255) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL,
  role ENUM('admin','doctor','patient') NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS departments (
  id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(100) NOT NULL UNIQUE, description TEXT
);
CREATE TABLE IF NOT EXISTS patients (
  id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL UNIQUE, phone VARCHAR(30), birth_date DATE,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS doctors (
  id INT AUTO_INCREMENT PRIMARY KEY, user_id INT NOT NULL UNIQUE, department_id INT NOT NULL,
  specialization VARCHAR(120) NOT NULL, consultation_minutes INT NOT NULL DEFAULT 10,
  available_from TIME NOT NULL DEFAULT '09:00:00', available_to TIME NOT NULL DEFAULT '17:00:00',
  is_available BOOLEAN NOT NULL DEFAULT TRUE,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY (department_id) REFERENCES departments(id)
);
CREATE TABLE IF NOT EXISTS appointments (
  id INT AUTO_INCREMENT PRIMARY KEY, patient_id INT NOT NULL, doctor_id INT NOT NULL,
  appointment_date DATE NOT NULL, appointment_time TIME NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_patient_doctor_slot (patient_id, doctor_id, appointment_date, appointment_time),
  FOREIGN KEY (patient_id) REFERENCES patients(id), FOREIGN KEY (doctor_id) REFERENCES doctors(id),
  INDEX (doctor_id, appointment_date)
);
CREATE TABLE IF NOT EXISTS tokens (
  id INT AUTO_INCREMENT PRIMARY KEY, appointment_id INT NOT NULL UNIQUE, doctor_id INT NOT NULL,
  token_date DATE NOT NULL, number INT NOT NULL, label VARCHAR(20) NOT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'Waiting', queue_position INT NOT NULL DEFAULT 0,
  UNIQUE KEY uq_doctor_date_token (doctor_id, token_date, number),
  FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE CASCADE,
  FOREIGN KEY (doctor_id) REFERENCES doctors(id), INDEX (doctor_id, token_date, status)
);
CREATE TABLE IF NOT EXISTS consultation_history (
  id INT AUTO_INCREMENT PRIMARY KEY, token_id INT NOT NULL, action VARCHAR(30) NOT NULL,
  note VARCHAR(500), occurred_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, actor_user_id INT,
  FOREIGN KEY (token_id) REFERENCES tokens(id), FOREIGN KEY (actor_user_id) REFERENCES users(id),
  INDEX (token_id, occurred_at)
);
-- Queue entries are ordered tokens; all state transitions are recorded in consultation_history.
