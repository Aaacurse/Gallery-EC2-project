import os, re, secrets, smtplib
from email.message import EmailMessage
import psycopg
from flask import Blueprint, request, session, redirect, url_for, render_template, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

auth_bp = Blueprint("auth", __name__)

def db():
    return psycopg.connect(os.environ["DATABASE_URL"])

def log(conn, email, event):
    ip = request.headers.get("CF-Connecting-IP", request.remote_addr)
    conn.execute(
        "INSERT INTO auth_events (email, event, ip, user_agent) VALUES (%s, %s, %s, %s)",
        (email, event, ip, request.user_agent.string))

def is_allowed(conn, email):
    return conn.execute(
        "SELECT 1 FROM allowed_emails WHERE email = %s", (email,)).fetchone() is not None

def require_login():
    if request.endpoint in {"auth.login", "auth.verify", "static"}:
        return
    email = session.get("user")
    if email:
        with db() as conn:
            if is_allowed(conn, email):
                return
        session.clear()  # removed by admin
    if request.path.startswith("/api/"):
        return jsonify(error="Login required"), 401
    return redirect(url_for("auth.login"))

def send_otp(email, code):
    msg = EmailMessage()
    msg["Subject"] = "Your gallery login code"
    msg["From"], msg["To"] = os.environ["SMTP_USER"], email
    msg.set_content(f"Your code is {code}. It expires in 5 minutes.")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
        server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        server.send_message(msg)

def show(step, error=""):
    return render_template("login.html", step=step, error=error)

def create_otp(email):
    with db() as conn:
        if not is_allowed(conn, email):
            log(conn, email, "email_not_allowed")
            return None
        user_id = conn.execute(
            """INSERT INTO users (email) VALUES (%s)
               ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email
               RETURNING id""", (email,)).fetchone()[0]
        if conn.execute(
                """SELECT 1 FROM otp_codes WHERE user_id = %s
                   AND created_at > now() - interval '60 seconds'""", (user_id,)).fetchone():
            log(conn, email, "otp_rate_limited")
            return None
        code = f"{secrets.randbelow(10**6):06d}"
        otp_id = conn.execute(
            """INSERT INTO otp_codes (user_id, code_hash, expires_at)
               VALUES (%s, %s, now() + interval '5 minutes') RETURNING id""",
            (user_id, generate_password_hash(code))).fetchone()[0]
        return otp_id, code

def check_otp(email, code):
    with db() as conn:
        row = conn.execute(
            """SELECT o.id, o.code_hash, o.used_at, o.expires_at <= now()
               FROM otp_codes o
               JOIN users u ON u.id = o.user_id
               JOIN allowed_emails a ON a.email = u.email
               WHERE u.email = %s ORDER BY o.id DESC LIMIT 1""", (email,)).fetchone()
        if not row:
            event = "otp_missing"
        elif row[2]:
            event = "otp_already_used"
        elif row[3]:
            event = "otp_expired"
        elif not conn.execute(
                """UPDATE otp_codes SET attempts = attempts + 1
                   WHERE id = %s AND attempts < 5 RETURNING id""", (row[0],)).fetchone():
            event = "otp_locked"
        elif not check_password_hash(row[1], code):
            event = "otp_wrong"
        elif not conn.execute(
                """UPDATE otp_codes SET used_at = now()
                   WHERE id = %s AND used_at IS NULL RETURNING id""", (row[0],)).fetchone():
            event = "otp_already_used"
        else:
            event = "login_success"
            conn.execute("UPDATE users SET last_login_at = now() WHERE email = %s", (email,))
        log(conn, email, event)
        return event == "login_success"

@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return show("email")
    email = request.form.get("email", "").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return show("email", "Enter a valid email")
    otp = create_otp(email)
    if otp:
        otp_id, code = otp
        try:
            send_otp(email, code)
            event = "otp_sent"
        except (smtplib.SMTPException, OSError):
            event = "otp_send_failed"
        with db() as conn:
            if event == "otp_send_failed":
                conn.execute("DELETE FROM otp_codes WHERE id = %s", (otp_id,))
            log(conn, email, event)
    session["pending"] = email
    return redirect(url_for("auth.verify"))

@auth_bp.route("/verify", methods=["GET", "POST"])
def verify():
    email = session.get("pending")
    if not email:
        return redirect(url_for("auth.login"))
    if request.method == "GET":
        return show("otp")
    if check_otp(email, request.form.get("otp", "").strip()):
        session.clear()
        session.permanent = True
        session["user"] = email
        return redirect(url_for("home"))
    return show("otp", "Wrong or expired code")

@auth_bp.post("/logout")
def logout():
    email = session.get("user")
    if email:
        with db() as conn:
            log(conn, email, "logout")
    session.clear()
    return redirect(url_for("auth.login"))