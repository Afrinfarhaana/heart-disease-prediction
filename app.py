import random

from flask import Flask, render_template, request, redirect, session, send_file
import sqlite3
import pickle
import numpy as np
from werkzeug.security import generate_password_hash, check_password_hash
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from datetime import datetime
import os
from flask import Flask, render_template
import smtplib
from email.mime.text import MIMEText
def send_email(to_email, subject, message):

    sender_email = "yourgmail@gmail.com"
    app_password = "your_16_digit_app_password"

    msg = MIMEText(message)
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = to_email

    server = smtplib.SMTP("smtp.gmail.com", 587)
    server.starttls()
    server.login(sender_email, app_password)
    server.send_message(msg)
    server.quit()

base_dir = os.path.abspath(os.path.dirname(__file__))


app = Flask(__name__,template_folder=os.path.join(base_dir, "templates"),
    static_folder=os.path.join(base_dir, "static")
)
print("Current Working Directory:", os.getcwd())
print("Project Base Directory:", base_dir)
print("Files in Base Directory:", os.listdir(base_dir))
app.secret_key = "cardiocare_secret"

model = pickle.load(open("model.pkl", "rb"))
scaler = pickle.load(open("scaler.pkl", "rb"))

# ---------------- DATABASE ----------------

def init_db():
    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        email TEXT UNIQUE,
        password TEXT,
        role TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS predictions(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        probability REAL,
        risk TEXT,
        date TEXT
    )
    """)

    cur.execute('''
    CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE,
    email TEXT,
    password TEXT
)
''')

    cur.execute('''
    CREATE TABLE IF NOT EXISTS history(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT,
    age INTEGER,
    probability REAL,
    risk TEXT,
    date TEXT
)
''')

    cur.execute("""
    CREATE TABLE IF NOT EXISTS appointments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        doctor TEXT,
        date TEXT,
        time TEXT,
        status TEXT,
        notes TEXT
    )
    """)

    conn.commit()
    conn.close()

init_db()

# ---------------- HOME ----------------

@app.route("/")
def home():
    return render_template("home.html")

# ---------------- REGISTER ----------------

from werkzeug.security import generate_password_hash

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name")
        email = request.form.get("email")
        password = request.form.get("password")
        confirm = request.form.get("confirm_password")
        role = request.form.get("role")

        if password != confirm:
            return "Passwords do not match"

        hashed_password = generate_password_hash(password)

        conn = sqlite3.connect("database.db")
        conn.execute("""
        INSERT INTO users(name,email,password,role)
        VALUES(?,?,?,?)
        """, (name,email,hashed_password,role))
        conn.commit()
        conn.close()

        return redirect("/login")

    return render_template("register.html")
# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = sqlite3.connect("database.db")
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE email=?", (email,))
        user = cur.fetchone()
        conn.close()

        if user and check_password_hash(user[3], password):
            session["username"] = user[1]   # or whatever column stores name
            session["user_id"] = user[0]
            session["name"] = user[1]
            session["role"] = user[4]

            if user[4] == "doctor":
                return redirect("/doctor_dashboard")
            elif user[4] == "admin":
                return redirect("/admin_dashboard")
            else:
                return redirect("/patient_dashboard")

    return render_template("login.html")




# ---------------- DOCTOR DASHBOARD ----------------

@app.route("/doctor_dashboard")
def doctor_dashboard():

    if session.get("role") != "doctor":
        return redirect("/")

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("""
    SELECT appointments.id, users.name,
       appointments.date, appointments.time,
       appointments.status, appointments.notes
FROM appointments
JOIN users ON users.id = appointments.user_id
""")

    appointments = cur.fetchall()
    conn.close()

    return render_template("doctor_dashboard.html",
                           appointments=appointments)


@app.route("/approve/<int:id>")
def approve(id):

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("""
    SELECT users.email, users.name
    FROM appointments
    JOIN users ON users.id = appointments.user_id
    WHERE appointments.id=?
    """, (id,))

    user = cur.fetchone()

    cur.execute("UPDATE appointments SET status='Approved' WHERE id=?", (id,))
    conn.commit()
    conn.close()

    return redirect("/doctor_dashboard")

@app.route("/reject/<int:id>")
def reject(id):

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()
    cur.execute("UPDATE appointments SET status='Rejected' WHERE id=?", (id,))
    conn.commit()
    conn.close()

    return redirect("/doctor_dashboard")

@app.route("/add_notes/<int:id>", methods=["POST"])
def add_notes(id):

    notes = request.form["notes"]

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()
    cur.execute("UPDATE appointments SET notes=? WHERE id=?", (notes,id))
    conn.commit()
    conn.close()

    return redirect("/doctor_dashboard")

# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin_dashboard")
def admin():
    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM appointments")
    total = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM appointments WHERE status='Approved'")
    approved = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM appointments WHERE status='Pending'")
    pending = cur.fetchone()[0]

    conn.close()

    return render_template("admin_dashboard.html",
                           total=total,
                           approved=approved,
                           pending=pending)

#------P_D-----

@app.route("/patient_dashboard", methods=["GET", "POST"])
def patient_dashboard():

    # 🔐 Login Protection
    if "user_id" not in session:
        return redirect("/login")

    if request.method == "POST":

        try:
            # ==============================
            # 1️⃣ Collect ALL 13 Features
            # ==============================
            age = float(request.form["age"])
            sex = float(request.form["sex"])
            cp = float(request.form["cp"])
            trestbps = float(request.form["trestbps"])
            chol = float(request.form["chol"])
            fbs = float(request.form["fbs"])
            restecg = float(request.form["restecg"])
            thalach = float(request.form["thalach"])
            exang = float(request.form["exang"])
            oldpeak = float(request.form["oldpeak"])
            slope = float(request.form["slope"])
            ca = float(request.form["ca"])
            thal = float(request.form["thal"])

            # ==============================
            # 2️⃣ Create Feature Array
            # ==============================
            features = [[
                age, sex, cp, trestbps, chol,
                fbs, restecg, thalach, exang,
                oldpeak, slope, ca, thal
            ]]

            features = scaler.transform(features)

            # ==============================
            # 3️⃣ Prediction
            # ==============================
            prediction = model.predict(features)
            probability_value = model.predict_proba(features)[0][1]
            probability = round(probability_value * 100, 2)

            # ==============================
            # 4️⃣ Risk Classification
            # ==============================
            if probability < 20:
                risk = "Very Low Risk"
            elif probability < 50:
                risk = "Moderate Risk"
            elif probability < 80:
                risk = "High Risk"
            else:
                risk = "Critical Risk"

            # ==============================
            # 5️⃣ Clinical Interpretation
            # ==============================
            if prediction[0] == 0:
                disease_name = "No Significant Heart Disease"
                interpretation = "No major ischemic abnormalities detected."
            else:
                disease_name = "Coronary Artery Disease Risk"
                interpretation = "Findings suggest possible coronary artery obstruction requiring cardiology evaluation."

            # ==============================
            # 6️⃣ Observed Risk Factors
            # ==============================
            risk_factors = []

            if trestbps > 140:
                risk_factors.append("Elevated Resting Blood Pressure")

            if chol > 240:
                risk_factors.append("High Serum Cholesterol")

            if exang == 1:
                risk_factors.append("Exercise Induced Angina")

            if oldpeak > 2:
                risk_factors.append("Significant ST Depression")

            if not risk_factors:
                risk_factors.append("No major abnormal clinical indicators detected.")

            # ==============================
            # 7️⃣ Recommended Tests
            # ==============================
            if risk in ["High Risk", "Critical Risk"]:
                recommended_tests = [
                    "Electrocardiogram (ECG)",
                    "Cardiac Enzyme Test (Troponin)",
                    "Coronary Angiography",
                    "Echocardiogram"
                ]
                urgency = "Immediate Medical Attention Required"
            elif risk == "Moderate Risk":
                recommended_tests = [
                    "Stress Test",
                    "Echocardiogram",
                    "Lipid Profile"
                ]
                urgency = "Consult Within 3-5 Days"
            else:
                recommended_tests = [
                    "Routine ECG",
                    "Blood Pressure Monitoring"
                ]
                urgency = "Routine Check-up Recommended"

            # ==============================
            # 8️⃣ Lifestyle Advice
            # ==============================
            lifestyle_advice = [
                "Maintain low-sodium heart-healthy diet",
                "Exercise at least 30 minutes daily",
                "Avoid smoking and alcohol",
                "Maintain healthy weight",
                "Regular health monitoring"
            ]

            # ==============================
            # 9️⃣ Save to Session (For PDF)
            # ==============================
            session["latest_risk"] = risk
            session["latest_probability"] = probability
            session["latest_age"] = age
            session["latest_gender"] = "Male" if sex == 1 else "Female"
            session["latest_interpretation"] = interpretation
            session["latest_risk_factors"] = risk_factors
            session["latest_tests"] = recommended_tests
            session["latest_advice_list"] = lifestyle_advice
            session["latest_urgency"] = urgency

            # ==============================
            # 🔟 Save History in Database
            # ==============================
            conn = sqlite3.connect("database.db")
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO predictions (user_id, probability, risk, date)
                VALUES (?, ?, ?, ?)
            """, (
                session["user_id"],
                probability,
                risk,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ))
            conn.commit()
            conn.close()

            # ==============================
            # 🚀 SHOW FULL CLINICAL REPORT
            # ==============================
            return render_template(
                "clinical_report.html",
                patient_name=session.get("username", "Patient"),
                age=age,
                gender="Male" if sex == 1 else "Female",
                report_id="HCR-" + str(random.randint(10000,99999)),
                report_date=datetime.now().strftime("%d %B %Y"),
                risk_level=risk,
                probability=probability,
                disease_name=disease_name,
                interpretation=interpretation,
                risk_factors=risk_factors,
                recommended_tests=recommended_tests,
                lifestyle_advice=lifestyle_advice,
                specialist="Cardiologist",
                urgency=urgency
            )

        except Exception as e:
            return f"Prediction Error: {str(e)}"

    # GET Request
    return render_template("patient_dashboard.html")

#-------- HISTORY-----

@app.route("/prediction_history")
def prediction_history():

    # 🔐 Login protection
    if "user_id" not in session:
        return redirect("/login")

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("""
        SELECT probability, risk, date
        FROM predictions
        WHERE user_id=?
        ORDER BY id DESC
    """, (session["user_id"],))

    data = cur.fetchall()
    conn.close()

    return render_template("prediction_history.html", data=data)

# ---------------- REPORT ----------------

from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from flask import send_file
from datetime import datetime
import os

@app.route("/download_report")
def download_report():

    if "latest_risk" not in session:
        return redirect("/patient_dashboard")

    file_path = "static/heart_report.pdf"
    doc = SimpleDocTemplate(file_path)
    elements = []
    styles = getSampleStyleSheet()

    # HEADER
    elements.append(Paragraph("HEART DISEASE CLINICAL ANALYSIS REPORT", styles['Title']))
    elements.append(Spacer(1, 0.3 * inch))

    # Patient Info
    elements.append(Paragraph(f"Age: {session.get('latest_age')}", styles['Normal']))
    elements.append(Paragraph(f"Gender: {session.get('latest_gender')}", styles['Normal']))
    elements.append(Paragraph(f"Report Date: {datetime.now().strftime('%d-%m-%Y')}", styles['Normal']))
    elements.append(Spacer(1, 0.3 * inch))

    # Risk Summary
    elements.append(Paragraph(f"Risk Level: {session.get('latest_risk')}", styles['Normal']))
    elements.append(Paragraph(f"Probability: {session.get('latest_probability')}%", styles['Normal']))
    elements.append(Spacer(1, 0.3 * inch))

    # Interpretation
    elements.append(Paragraph("Clinical Interpretation:", styles['Heading2']))
    elements.append(Paragraph(session.get("latest_interpretation"), styles['Normal']))
    elements.append(Spacer(1, 0.3 * inch))

    # Risk Factors
    elements.append(Paragraph("Observed Risk Factors:", styles['Heading2']))
    risk_factors = session.get("latest_risk_factors", [])
    elements.append(ListFlowable(
        [ListItem(Paragraph(factor, styles['Normal'])) for factor in risk_factors]
    ))
    elements.append(Spacer(1, 0.3 * inch))

    # Recommended Tests
    elements.append(Paragraph("Recommended Investigations:", styles['Heading2']))
    tests = session.get("latest_tests", [])
    elements.append(ListFlowable(
        [ListItem(Paragraph(test, styles['Normal'])) for test in tests]
    ))
    elements.append(Spacer(1, 0.3 * inch))

    # Lifestyle Advice
    elements.append(Paragraph("Lifestyle & Medical Advice:", styles['Heading2']))
    advice_list = session.get("latest_advice_list", [])
    elements.append(ListFlowable(
        [ListItem(Paragraph(advice, styles['Normal'])) for advice in advice_list]
    ))
    elements.append(Spacer(1, 0.3 * inch))

    # Specialist
    elements.append(Paragraph("Specialist Referral:", styles['Heading2']))
    elements.append(Paragraph("Recommended Specialist: Cardiologist", styles['Normal']))
    elements.append(Paragraph(f"Urgency: {session.get('latest_urgency')}", styles['Normal']))
    elements.append(Spacer(1, 0.5 * inch))

    # Disclaimer
    elements.append(Paragraph(
        "Disclaimer: This report is generated using Machine Learning analysis "
        "and does not replace professional medical diagnosis. "
        "Consult a certified cardiologist for confirmation.",
        styles['Normal']
    ))

    doc.build(elements)

    return send_file(file_path, as_attachment=True)
# ---------------- APPOINTMENT ----------------

@app.route("/appointment", methods=["GET", "POST"])
def appointment():

    if "user_id" not in session:
        return redirect("/login")

    if request.method == "POST":
        doctor = request.form.get("doctor")
        date = request.form.get("date")
        time = request.form.get("time")
        notes = request.form.get("notes", "")

        conn = sqlite3.connect("database.db", timeout=10)
        cur = conn.cursor()

        # Check slot
        cur.execute("""
        SELECT * FROM appointments
        WHERE doctor=? AND date=? AND time=? AND status!='Rejected'
        """, (doctor, date, time))

        existing = cur.fetchone()

        if existing:
            conn.close()
            return "Time slot already booked. Choose another."

        cur.execute("""
        INSERT INTO appointments (user_id, doctor, date, time, status, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        """, (session["user_id"], doctor, date, time, "Pending", notes))

        conn.commit()
        conn.close()

        return redirect("/my_appointments")

    return render_template("appointment.html")

@app.route("/my_appointments")
def my_appointments():

    if "user_id" not in session:
        return redirect("/login")

    conn = sqlite3.connect("database.db")
    cur = conn.cursor()

    cur.execute("""
    SELECT id, doctor, date, time, status, notes
    FROM appointments
    WHERE user_id=?
    """, (session["user_id"],))

    data = cur.fetchall()
    conn.close()

    return render_template("my_appointments.html", data=data)

# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")

if __name__ == "__main__":
    app.run(debug=True)