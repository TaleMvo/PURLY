"""
Pur En Lonyo Oil Seed Growers Cooperative - Management System
Flask application. Runs against the MySQL/MariaDB that comes with XAMPP.

Start it with start.bat (Windows) or:  python run_server.py
"""

import csv
import io
import json
import os
import re
import secrets
import smtplib
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from functools import wraps
from uuid import uuid4

import pymysql
from dotenv import load_dotenv
from flask import (
    Flask, Response, abort, flash, jsonify, redirect, render_template,
    request, send_file, session, url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFError, CSRFProtect
from PIL import Image, UnidentifiedImageError
from pymysql.err import IntegrityError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

# =========================================================
# CONFIGURATION
# =========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

load_dotenv(os.path.join(BASE_DIR, ".env"))

REGISTRATION_FEE = 10000      # UGX per year
SHARE_VALUE = 120000          # UGX per share
MAX_SHARES = 10
MAX_IMAGE_BYTES = 5 * 1024 * 1024


def _secret_key():
    """Use FLASK_SECRET_KEY from .env, or create one and keep it in instance/."""
    key = os.environ.get("FLASK_SECRET_KEY", "").strip()
    if key:
        return key
    key_file = os.path.join(INSTANCE_DIR, "secret_key")
    if os.path.exists(key_file):
        with open(key_file, encoding="utf-8") as fh:
            return fh.read().strip()
    key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key


app = Flask(__name__)
# Lets XAMPP's Apache serve the app at http://localhost/purenlonyo (see xampp/README).
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
app.secret_key = _secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=60),
    # Whole request limit (several gallery photos at once). Each image is
    # still limited to 5 MB in save_image().
    MAX_CONTENT_LENGTH=30 * 1024 * 1024,
    # Public pages may stay open for hours; tie the token to the session only.
    WTF_CSRF_TIME_LIMIT=None,
    UPLOAD_FOLDER=os.path.join(app.static_folder, "uploads"),
)

csrf = CSRFProtect(app)


def prepare_upload_folder():
    """
    On Render (or any host where the code folder is wiped on each deploy), set
    UPLOAD_DIR to a persistent disk path such as /var/data/uploads. The first
    start copies the bundled photos there, then static/uploads points to it.
    """
    target = os.environ.get("UPLOAD_DIR", "").strip()
    if not target:
        return
    import shutil
    link = os.path.join(app.static_folder, "uploads")
    os.makedirs(target, exist_ok=True)
    if os.path.islink(link):
        return
    if os.path.isdir(link):
        for root, _, files in os.walk(link):
            for name in files:
                src = os.path.join(root, name)
                dst = os.path.join(target, os.path.relpath(src, link))
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    shutil.copy2(src, dst)
        shutil.rmtree(link)
    os.symlink(target, link)


prepare_upload_folder()

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
IMAGE_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}

APPLICATION_STATUSES = ["Pending", "Under Review", "Approved", "Rejected"]
PAYMENT_STATUSES = ["Verified", "Unverified"]
SUPPLY_STATUSES = ["Pending", "Contacted", "Processing", "Completed", "Cancelled"]
PRODUCT_STATUSES = ["Available", "Out of Stock", "Inactive"]
PRODUCT_UNITS = ["Kg", "Tonnes", "Bags", "Litres", "Pieces"]
CROPS = ["Sunflower", "Soya Beans", "Maize", "Simsim", "Tomatoes", "Cabbages", "Other"]


# =========================================================
# DATABASE
# =========================================================

class DatabaseUnavailable(Exception):
    """Raised when MySQL (XAMPP) is not running or the database is missing."""


def db_ssl_options():
    """Cloud MySQL (TiDB Cloud, Aiven, Railway...) needs an encrypted connection: set DB_SSL=1."""
    if os.environ.get("DB_SSL", "0") != "1":
        return {}
    ca = os.environ.get("DB_SSL_CA", "").strip()
    if not ca:
        import certifi
        ca = certifi.where()
    return {"ssl_ca": ca, "ssl_verify_cert": True, "ssl_verify_identity": True}


def get_db_connection():
    try:
        return pymysql.connect(
            **db_ssl_options(),
            host=os.environ.get("DB_HOST", "localhost"),
            port=int(os.environ.get("DB_PORT", "3306") or 3306),
            user=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            database=os.environ.get("DB_NAME", "pur_en_lonyo"),
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5,
        )
    except pymysql.err.OperationalError as exc:
        raise DatabaseUnavailable(str(exc)) from exc


def query_all(sql, params=None):
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall()
    finally:
        connection.close()


def query_one(sql, params=None):
    rows = query_all(sql, params)
    return rows[0] if rows else None


def execute(sql, params=None):
    """Run one INSERT/UPDATE/DELETE and commit. Returns (rowcount, lastrowid)."""
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            result = (cursor.rowcount, cursor.lastrowid)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# =========================================================
# HELPERS
# =========================================================

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user" not in session:
            return redirect(url_for("login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def safe_next(default_endpoint, **values):
    """Redirect target from a form's hidden 'next' field (only local paths)."""
    target = (request.form.get("next") or request.args.get("next") or "").strip()
    if target.startswith("/") and not target.startswith("//") and "\\" not in target:
        root = request.script_root or ""
        return target if (root and target.startswith(root + "/")) else root + target
    return url_for(default_endpoint, **values)


def form_text(name, max_length=None):
    value = (request.form.get(name) or "").strip()
    if max_length:
        value = value[:max_length]
    return value


def to_decimal(value, default=None, minimum=0):
    """Turn form text into a Decimal. Returns default for blank, raises ValueError for junk."""
    value = (str(value) if value is not None else "").replace(",", "").strip()
    if value == "":
        return default
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError(value)
    if not number.is_finite() or (minimum is not None and number < minimum):
        raise ValueError(value)
    return number


def to_int(value, default=0, minimum=0):
    number = to_decimal(value, None, minimum)
    if number is None:
        return default
    if number != int(number):
        raise ValueError(value)
    return int(number)


def parse_date(value):
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def normalize_ugandan_phone(phone):
    """Return a 10-digit local mobile number (07XXXXXXXX) or None."""
    if not phone:
        return None
    phone = re.sub(r"[\s\-()]", "", str(phone).strip())
    if phone.startswith("+256"):
        phone = "0" + phone[4:]
    elif phone.startswith("256"):
        phone = "0" + phone[3:]
    if not re.fullmatch(r"07\d{8}", phone):
        return None
    return phone


def valid_email(email):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email or ""))


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def upload_dir(*parts):
    folder = os.path.join(app.config["UPLOAD_FOLDER"], *parts)
    os.makedirs(folder, exist_ok=True)
    return folder


def save_image(file_storage, *folder_parts):
    """
    Check that an upload is a real JPG/PNG/WebP under 5 MB and save it under
    static/uploads/<folder_parts> with a random name. Returns the file name.
    Raises ValueError with a message for the user.
    """
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        raise ValueError("Only JPG, PNG and WebP images can be uploaded.")

    stream = file_storage.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size > MAX_IMAGE_BYTES:
        raise ValueError(f"“{file_storage.filename}” is larger than 5 MB. Please use a smaller photo.")

    try:
        with Image.open(stream) as img:
            img.verify()
        stream.seek(0)
        with Image.open(stream) as img:
            image_format = img.format
    except (UnidentifiedImageError, OSError):
        raise ValueError(f"“{file_storage.filename}” is not a valid image.")
    if image_format not in IMAGE_FORMATS:
        raise ValueError("Only JPG, PNG and WebP images can be uploaded.")

    filename = f"{uuid4().hex}.{IMAGE_FORMATS[image_format]}"
    stream.seek(0)
    file_storage.save(os.path.join(upload_dir(*folder_parts), filename))
    return filename


def remove_upload(filename, *folder_parts):
    """Delete an uploaded file, staying inside its folder."""
    if not filename:
        return
    folder = os.path.realpath(os.path.join(app.config["UPLOAD_FOLDER"], *folder_parts))
    path = os.path.realpath(os.path.join(folder, os.path.basename(filename)))
    if os.path.dirname(path) == folder and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            app.logger.warning("Could not delete %s", path)


def csv_safe(value):
    """Stop spreadsheet formula injection in exported CSV files."""
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M:%S") if isinstance(value, datetime) else value.strftime("%Y-%m-%d")
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def csv_response(rows, header, filename):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        "﻿" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Cache-Control": "no-store",
        },
    )


def event_status(event):
    return "Upcoming" if event["event_date"] >= date.today() else "Past"


def send_notification_email(subject, body):
    """Optional: email the office when SMTP settings are filled in .env."""
    host = os.environ.get("SMTP_HOST", "").strip()
    sender = os.environ.get("SMTP_EMAIL", "").strip()
    password = os.environ.get("SMTP_APP_PASSWORD", "").strip()
    receiver = os.environ.get("CONTACT_RECEIVER_EMAIL", "").strip() or sender
    if not (host and sender and password and receiver):
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = receiver
        msg.set_content(body)
        with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587") or 587), timeout=10) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(msg)
        return True
    except Exception:
        app.logger.exception("Could not send notification email")
        return False


# =========================================================
# TEMPLATE FILTERS & SHARED DATA
# =========================================================

@app.template_filter("money")
def money_filter(value):
    try:
        return "{:,.0f}".format(Decimal(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        return "0"


@app.template_filter("qty")
def qty_filter(value):
    """12.00 -> 12, 12.50 -> 12.5"""
    if value is None or value == "":
        return ""
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError, TypeError):
        return value
    text = "{:,.2f}".format(number)
    return text.rstrip("0").rstrip(".") if "." in text else text


@app.template_filter("fdate")
def date_filter(value, fmt="%d %b %Y"):
    if not value:
        return "—"
    if isinstance(value, str):
        return value
    return value.strftime(fmt)


@app.template_filter("ftime")
def time_filter(value):
    """MySQL TIME arrives as timedelta; show it as 9:30 AM."""
    if not isinstance(value, timedelta) and not value:
        return ""
    if isinstance(value, timedelta):
        total = int(value.total_seconds()) % (24 * 3600)
        value = (datetime.min + timedelta(seconds=total)).time()
    if hasattr(value, "strftime"):
        return value.strftime("%I:%M %p").lstrip("0")
    return str(value)


@app.template_filter("time_input")
def time_input_filter(value):
    """Value for <input type=time>."""
    if isinstance(value, timedelta):
        total = int(value.total_seconds()) % (24 * 3600)
        return f"{total // 3600:02d}:{(total % 3600) // 60:02d}"
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    return value or ""


@app.template_filter("per_unit")
def per_unit_filter(unit):
    """'Bags' -> 'bag', 'Kg' -> 'kg' for text like 'UGX 2,000 per bag'."""
    singular = {"kg": "kg", "tonnes": "tonne", "bags": "bag", "litres": "litre", "pieces": "piece"}
    unit = (unit or "").strip()
    return singular.get(unit.lower(), unit)


@app.template_filter("slug")
def slug_filter(value):
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").lower()).strip("-")


@app.context_processor
def inject_globals():
    data = {
        "now": datetime.now(),
        "today": date.today(),
        "REGISTRATION_FEE": REGISTRATION_FEE,
        "SHARE_VALUE": SHARE_VALUE,
        "MAX_SHARES": MAX_SHARES,
        "badges": {},
    }
    if "user" in session and request.endpoint and request.endpoint != "static":
        try:
            data["badges"] = query_one("""
                SELECT
                    (SELECT COUNT(*) FROM membership_applications WHERE status = 'Pending') AS applications,
                    (SELECT COUNT(*) FROM supply_requests WHERE status = 'Pending') AS supply,
                    (SELECT COUNT(*) FROM contact_messages WHERE is_read = 0) AS messages
            """) or {}
        except Exception:
            data["badges"] = {}
    return data


# =========================================================
# ERROR PAGES
# =========================================================

def wants_json():
    return (
        request.accept_mimetypes.best == "application/json"
        or request.path.startswith("/membership/check-status")
        or request.path.startswith("/public/membership/apply")
        or (request.path == "/contact" and request.method == "POST")
    )


@app.errorhandler(DatabaseUnavailable)
def handle_db_down(error):
    app.logger.error("Database unavailable: %s", error)
    if wants_json():
        return jsonify(success=False, message="The system database is offline. Please try again later."), 503
    return render_template("errors/database.html", detail=str(error)), 503


@app.errorhandler(CSRFError)
def handle_csrf(error):
    message = "This form has expired. Refresh the page and try again."
    if wants_json():
        return jsonify(success=False, message=message), 400
    return render_template("errors/error.html", code=400, title="Form expired", message=message), 400


@app.errorhandler(HTTPException)
def handle_http_error(error):
    titles = {
        404: ("Page not found", "The page you are looking for does not exist or was moved."),
        405: ("Action not allowed", "That action cannot be done this way. Use the buttons on the page."),
        413: ("File too large", "The upload is too large. Each photo must be under 5 MB."),
        429: ("Too many attempts", "Too many attempts from this device. Wait a few minutes and try again."),
    }
    title, message = titles.get(error.code, (error.name, error.description))
    if wants_json():
        return jsonify(success=False, message=message), error.code
    return render_template("errors/error.html", code=error.code, title=title, message=message), error.code


@app.errorhandler(500)
def handle_server_error(error):
    original = getattr(error, "original_exception", None)
    if isinstance(original, DatabaseUnavailable):
        return handle_db_down(original)
    if wants_json():
        return jsonify(success=False, message="Something went wrong. Please try again."), 500
    return render_template(
        "errors/error.html", code=500, title="Something went wrong",
        message="The system could not finish that action. Please try again. If it keeps happening, check the server window for details.",
    ), 500


# =========================================================
# AUTHENTICATION
# =========================================================

@app.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if "user" in session and request.method == "GET":
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = form_text("username", 100)
        password = request.form.get("password", "")

        admin = query_one("""
            SELECT id, username, password_hash, full_name, role, is_active
            FROM admin_users WHERE username = %s LIMIT 1
        """, (username,))

        if admin and admin["is_active"] and check_password_hash(admin["password_hash"], password):
            session.clear()
            session.permanent = True
            session["user"] = admin["username"]
            session["admin_id"] = admin["id"]
            session["admin_name"] = admin["full_name"]
            session["role"] = admin["role"]
            execute("UPDATE admin_users SET last_login = NOW() WHERE id = %s", (admin["id"],))
            return redirect(safe_next("dashboard"))

        return render_template("login.html", error="Wrong username or password.", username=username), 401

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have signed out.", "success")
    return redirect(url_for("login"))


# =========================================================
# DASHBOARD
# =========================================================

@app.route("/dashboard")
@login_required
def dashboard():
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total_members,
                    COALESCE(SUM(membership_status = 'Active'), 0) AS active_members,
                    COALESCE(SUM(number_of_shares), 0) AS total_shares,
                    COALESCE(SUM(share_capital), 0) AS share_capital
                FROM members
            """)
            member_stats = cursor.fetchone()

            cursor.execute("SELECT COUNT(*) AS total FROM products")
            total_products = cursor.fetchone()["total"]

            cursor.execute("SELECT COUNT(*) AS total FROM events")
            total_events = cursor.fetchone()["total"]

            cursor.execute("SELECT COUNT(*) AS total FROM supply_requests WHERE status = 'Pending'")
            pending_supply_requests = cursor.fetchone()["total"]

            cursor.execute("""
                SELECT sr.id, sr.customer_name, sr.customer_phone, sr.status,
                       sr.created_at, p.product_name
                FROM supply_requests sr
                JOIN products p ON sr.product_id = p.id
                ORDER BY sr.created_at DESC, sr.id DESC
                LIMIT 5
            """)
            recent_supply_requests = cursor.fetchall()

            cursor.execute("""
                SELECT
                    COUNT(*) AS total_applications,
                    COALESCE(SUM(status = 'Pending'), 0) AS pending_applications,
                    COALESCE(SUM(status = 'Approved'), 0) AS approved_applications,
                    COALESCE(SUM(payment_status = 'Verified'), 0) AS verified_payments,
                    COALESCE(SUM(registered_member_id IS NOT NULL), 0) AS registered_applicants
                FROM membership_applications
            """)
            membership_stats = cursor.fetchone()

            cursor.execute("""
                SELECT id, application_number, full_name, status, payment_status, created_at
                FROM membership_applications
                ORDER BY created_at DESC, id DESC
                LIMIT 5
            """)
            recent_membership_applications = cursor.fetchall()

            cursor.execute("""
                SELECT h.action_type, h.old_value, h.new_value, h.changed_by, h.changed_at,
                       a.id AS application_id, a.application_number, a.full_name
                FROM membership_application_history AS h
                JOIN membership_applications AS a ON h.application_id = a.id
                ORDER BY h.changed_at DESC, h.id DESC
                LIMIT 6
            """)
            recent_activities = cursor.fetchall()

            cursor.execute("""
                SELECT id, title, event_date, event_time, location
                FROM events
                WHERE event_date >= CURDATE()
                ORDER BY event_date ASC, event_time ASC
                LIMIT 4
            """)
            upcoming_events = cursor.fetchall()
    finally:
        connection.close()

    return render_template(
        "dashboard.html",
        member_stats=member_stats,
        total_members=member_stats["total_members"],
        active_members=member_stats["active_members"],
        total_products=total_products,
        total_events=total_events,
        pending_supply_requests=pending_supply_requests,
        recent_supply_requests=recent_supply_requests,
        membership_stats=membership_stats,
        recent_activities=recent_activities,
        recent_membership_applications=recent_membership_applications,
        upcoming_events=upcoming_events,
    )


# =========================================================
# MEMBERS
# =========================================================

def member_filters():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    where = " WHERE 1=1 "
    params = []
    if search:
        where += " AND (full_name LIKE %s OR membership_number LIKE %s OR phone LIKE %s OR main_crop LIKE %s) "
        params.extend([f"%{search}%"] * 4)
    if status in ("Active", "Inactive"):
        where += " AND membership_status = %s "
        params.append(status)
    else:
        status = ""
    return search, status, where, params


@app.route("/members")
@login_required
def members():
    search, status, where, params = member_filters()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 20

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total,
                    COALESCE(SUM(membership_status = 'Active'), 0) AS active,
                    COALESCE(SUM(membership_status = 'Inactive'), 0) AS inactive,
                    COALESCE(SUM(number_of_shares), 0) AS shares
                FROM members
            """)
            stats = cursor.fetchone()

            cursor.execute("SELECT COUNT(*) AS total FROM members" + where, params)
            filtered_total = cursor.fetchone()["total"]

            total_pages = max(1, (filtered_total + per_page - 1) // per_page)
            page = min(page, total_pages)

            cursor.execute(
                "SELECT * FROM members" + where + " ORDER BY id DESC LIMIT %s OFFSET %s",
                params + [per_page, (page - 1) * per_page],
            )
            member_rows = cursor.fetchall()
    finally:
        connection.close()

    return render_template(
        "members.html",
        members=member_rows,
        total_members=stats["total"],
        active_members=stats["active"],
        inactive_members=stats["inactive"],
        total_shares=stats["shares"],
        search=search,
        status=status,
        page=page,
        per_page=per_page,
        filtered_total=filtered_total,
        total_pages=total_pages,
    )


@app.route("/members/export")
@login_required
def export_members():
    search, status, where, params = member_filters()
    rows = query_all("SELECT * FROM members" + where + " ORDER BY membership_number", params)
    header = ["Membership No.", "Full Name", "Gender", "Date of Birth", "National ID", "Phone",
              "Email", "Address", "Date Joined", "Status", "Membership Fee (UGX)",
              "Shares", "Share Capital (UGX)", "Main Crop", "Farm Location",
              "Farm Size (Acres)", "Estimated Production (Kg)"]
    data = [[
        csv_safe(m["membership_number"]), csv_safe(m["full_name"]), csv_safe(m["gender"]),
        csv_safe(m["date_of_birth"]), csv_safe(m["national_id"]), csv_safe(m["phone"]),
        csv_safe(m["email"]), csv_safe(m["address"]), csv_safe(m["date_joined"]),
        csv_safe(m["membership_status"]), m["membership_fee"], m["number_of_shares"],
        m["share_capital"], csv_safe(m["main_crop"]), csv_safe(m["farm_location"]),
        m["farm_size"] if m["farm_size"] is not None else "",
        m["estimated_production"] if m["estimated_production"] is not None else "",
    ] for m in rows]
    return csv_response(data, header, f"pur_en_lonyo_members_{date.today()}.csv")


def read_member_form():
    """Collect and check the add/edit member form. Returns (values, error)."""
    values = {
        "membership_number": form_text("membership_number", 50),
        "full_name": form_text("full_name", 150),
        "gender": form_text("gender", 10) or None,
        "date_of_birth": request.form.get("date_of_birth") or None,
        "national_id": form_text("national_id", 50) or None,
        "phone": form_text("phone", 30) or None,
        "email": form_text("email", 150) or None,
        "address": form_text("address", 255) or None,
        "date_joined": request.form.get("date_joined") or "",
        "membership_status": form_text("membership_status") or "Active",
        "main_crop": form_text("main_crop", 100) or None,
        "farm_location": form_text("farm_location", 255) or None,
    }

    if not values["membership_number"] or not values["full_name"]:
        return values, "Membership number and full name are required."
    if not parse_date(values["date_joined"]):
        return values, "Enter the date the member joined."
    if values["date_of_birth"] and not parse_date(values["date_of_birth"]):
        return values, "Date of birth is not a valid date."
    if values["membership_status"] not in ("Active", "Inactive"):
        values["membership_status"] = "Active"
    if values["email"] and not valid_email(values["email"]):
        return values, "Email address is not valid."
    if values["gender"] not in (None, "Male", "Female"):
        values["gender"] = None

    try:
        values["number_of_shares"] = to_int(request.form.get("number_of_shares"), 0)
        values["membership_fee"] = to_decimal(request.form.get("membership_fee"), Decimal(0))
        values["share_capital"] = to_decimal(
            request.form.get("share_capital"),
            Decimal(values["number_of_shares"] * SHARE_VALUE),
        )
        values["farm_size"] = to_decimal(request.form.get("farm_size"), None)
        values["estimated_production"] = to_decimal(request.form.get("estimated_production"), None)
    except ValueError:
        return values, "Fees, shares, farm size and production must be positive numbers."

    return values, None


MEMBER_COLUMNS = [
    "membership_number", "full_name", "gender", "date_of_birth", "national_id", "phone",
    "email", "address", "date_joined", "membership_status", "membership_fee",
    "share_capital", "number_of_shares", "main_crop", "farm_location", "farm_size",
    "estimated_production",
]


@app.route("/members/add", methods=["GET", "POST"])
@login_required
def add_member():
    if request.method == "POST":
        values, error = read_member_form()
        if not error and query_one("SELECT id FROM members WHERE membership_number = %s",
                                   (values["membership_number"],)):
            error = f"Membership number {values['membership_number']} is already used."
        if error:
            return render_template("add_member.html", error=error, member=values, crops=CROPS), 400

        _, member_id = execute(
            f"INSERT INTO members ({', '.join(MEMBER_COLUMNS)}) VALUES ({', '.join(['%s'] * len(MEMBER_COLUMNS))})",
            [values[c] for c in MEMBER_COLUMNS],
        )
        flash(f"{values['full_name']} was added as a member.", "success")
        return redirect(url_for("view_member", member_id=member_id))

    next_number = suggest_membership_number()
    return render_template("add_member.html", member={"membership_number": next_number,
                                                      "date_joined": date.today().isoformat()},
                           crops=CROPS)


def suggest_membership_number():
    """Suggest the next PEL### number based on existing ones."""
    rows = query_all("SELECT membership_number FROM members WHERE membership_number LIKE 'PEL%%'")
    highest = 0
    for row in rows:
        match = re.fullmatch(r"PEL-?(\d+)", row["membership_number"] or "")
        if match:
            highest = max(highest, int(match.group(1)))
    return f"PEL{highest + 1:03d}"


@app.route("/members/view/<int:member_id>")
@login_required
def view_member(member_id):
    member = query_one("SELECT * FROM members WHERE id = %s", (member_id,))
    if not member:
        abort(404)
    application = query_one(
        "SELECT id, application_number FROM membership_applications WHERE registered_member_id = %s",
        (member_id,),
    )
    return render_template("view_member.html", member=member, application=application)


@app.route("/members/edit/<int:member_id>", methods=["GET", "POST"])
@login_required
def edit_member(member_id):
    member = query_one("SELECT * FROM members WHERE id = %s", (member_id,))
    if not member:
        abort(404)

    if request.method == "POST":
        values, error = read_member_form()
        if not error and query_one(
            "SELECT id FROM members WHERE membership_number = %s AND id != %s",
            (values["membership_number"], member_id),
        ):
            error = f"Membership number {values['membership_number']} is already used by another member."
        if error:
            values["id"] = member_id
            return render_template("edit_member.html", member=values, error=error, crops=CROPS), 400

        execute(
            f"UPDATE members SET {', '.join(c + ' = %s' for c in MEMBER_COLUMNS)} WHERE id = %s",
            [values[c] for c in MEMBER_COLUMNS] + [member_id],
        )
        flash("Member details saved.", "success")
        return redirect(url_for("view_member", member_id=member_id))

    return render_template("edit_member.html", member=member, crops=CROPS)


@app.route("/members/delete/<int:member_id>", methods=["POST"])
@login_required
def delete_member(member_id):
    member = query_one("SELECT full_name FROM members WHERE id = %s", (member_id,))
    if not member:
        abort(404)
    execute("DELETE FROM members WHERE id = %s", (member_id,))
    flash(f"{member['full_name']} was removed from the member register.", "success")
    return redirect(url_for("members"))


# ---------------------------------------------------------
# MEMBER CSV IMPORT
# ---------------------------------------------------------

IMPORT_COLUMNS = ["membership_number", "full_name", "phone", "gender",
                  "number_of_shares", "membership_status"]


def import_file_path(token):
    if not token or not re.fullmatch(r"[a-f0-9]{32}", token):
        return None
    folder = os.path.join(INSTANCE_DIR, "imports")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, token + ".json")


@app.route("/members/template")
@login_required
def members_template():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(IMPORT_COLUMNS)
    writer.writerow(["PEL001", "Example Member", "0770000000", "Male", "1", "Active"])
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8")),
        mimetype="text/csv",
        as_attachment=True,
        download_name="pur_en_lonyo_members_template.csv",
    )


@app.route("/members/import", methods=["GET", "POST"])
@login_required
def members_import():
    if request.method == "GET":
        return render_template("member_import.html")

    file = request.files.get("file")
    if not file or not file.filename:
        return render_template("member_import.html", error="Choose a CSV file to upload."), 400
    if not file.filename.lower().endswith(".csv"):
        return render_template("member_import.html", error="The file must be a .csv file. In Excel use File → Save As → CSV."), 400

    raw = file.stream.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")   # Excel on Windows

    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return render_template("member_import.html", error="The CSV file has no member rows."), 400

    fieldnames = [(f or "").strip() for f in (reader.fieldnames or [])]
    missing = [c for c in IMPORT_COLUMNS if c not in fieldnames]
    if missing:
        return render_template("member_import.html",
                               error="These columns are missing: " + ", ".join(missing) +
                                     ". Download the template to see the right layout."), 400

    existing = {r["membership_number"] for r in query_all("SELECT membership_number FROM members")}
    valid_rows, errors, seen = [], [], set()

    for row_number, row in enumerate(rows, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        number = row.get("membership_number", "")
        name = row.get("full_name", "")
        if not any(row.values()):
            continue
        if not number:
            errors.append(f"Row {row_number}: membership number is missing.")
            continue
        if not name:
            errors.append(f"Row {row_number}: full name is missing.")
            continue
        if number in seen:
            errors.append(f"Row {row_number}: membership number {number} appears twice in the file.")
            continue
        seen.add(number)
        if number in existing:
            errors.append(f"Row {row_number}: membership number {number} is already in the system.")
            continue
        try:
            shares = to_int(row.get("number_of_shares"), 0)
        except ValueError:
            errors.append(f"Row {row_number}: number of shares must be a whole number.")
            continue
        status = row.get("membership_status", "").capitalize() or "Active"
        if status not in ("Active", "Inactive"):
            errors.append(f"Row {row_number}: status must be Active or Inactive.")
            continue
        gender = row.get("gender", "").capitalize()
        if gender in ("M",):
            gender = "Male"
        if gender in ("F",):
            gender = "Female"
        if gender not in ("Male", "Female", ""):
            errors.append(f"Row {row_number}: gender must be Male or Female.")
            continue

        valid_rows.append({
            "membership_number": number[:50],
            "full_name": name[:150],
            "phone": row.get("phone", "")[:30],
            "gender": gender or None,
            "number_of_shares": shares,
            "membership_status": status,
        })

    token = uuid4().hex
    with open(import_file_path(token), "w", encoding="utf-8") as fh:
        json.dump(valid_rows, fh)
    session["import_token"] = token

    return render_template(
        "member_import_results.html",
        valid_rows=valid_rows,
        errors=errors,
        total_rows=len(rows),
        valid_count=len(valid_rows),
        error_count=len(errors),
    )


@app.route("/members/import/confirm", methods=["POST"])
@login_required
def members_import_confirm():
    path = import_file_path(session.pop("import_token", None))
    if not path or not os.path.exists(path):
        flash("Nothing to import. Upload the CSV file again.", "error")
        return redirect(url_for("members_import"))

    with open(path, encoding="utf-8") as fh:
        valid_rows = json.load(fh)
    os.remove(path)

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            for m in valid_rows:
                cursor.execute("""
                    INSERT INTO members (membership_number, full_name, phone, gender,
                        number_of_shares, share_capital, membership_status, date_joined)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, CURDATE())
                """, (m["membership_number"], m["full_name"], m["phone"] or None, m["gender"],
                      m["number_of_shares"], m["number_of_shares"] * SHARE_VALUE,
                      m["membership_status"]))
        connection.commit()
    except IntegrityError:
        connection.rollback()
        flash("Import stopped: one of the membership numbers was added by someone else meanwhile. "
              "Nothing was imported. Upload the file again.", "error")
        return redirect(url_for("members_import"))
    finally:
        connection.close()

    flash(f"{len(valid_rows)} members imported.", "success")
    return redirect(url_for("members"))


# =========================================================
# EVENTS
# =========================================================

@app.route("/events")
@login_required
def events():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    all_events = query_all("SELECT * FROM events ORDER BY event_date DESC, event_time DESC")
    photo_counts = {r["event_id"]: r["n"] for r in query_all(
        "SELECT event_id, COUNT(*) AS n FROM event_images GROUP BY event_id")}

    today = date.today()
    filtered, upcoming, past, this_month = [], 0, 0, 0
    for event in all_events:
        event["status"] = event_status(event)
        event["photo_count"] = photo_counts.get(event["id"], 0)
        if event["status"] == "Upcoming":
            upcoming += 1
        else:
            past += 1
        if event["event_date"].year == today.year and event["event_date"].month == today.month:
            this_month += 1
        if search:
            haystack = " ".join(str(event.get(k) or "") for k in ("title", "location", "organizer")).lower()
            if search.lower() not in haystack:
                continue
        if status in ("Upcoming", "Past") and event["status"] != status:
            continue
        filtered.append(event)

    # Show upcoming soonest-first, then past newest-first.
    filtered.sort(key=lambda e: (e["status"] != "Upcoming",
                                 e["event_date"].toordinal() * (1 if e["status"] == "Upcoming" else -1)))

    return render_template(
        "events.html",
        events=filtered,
        total_events=len(all_events),
        total_upcoming=upcoming,
        total_past=past,
        events_this_month=this_month,
        search=search,
        status=status,
    )


def read_event_form():
    values = {
        "title": form_text("title", 200),
        "description": form_text("description"),
        "event_date": request.form.get("event_date", "").strip(),
        "event_time": request.form.get("event_time") or None,
        "location": form_text("location", 200),
        "organizer": form_text("organizer", 150),
    }
    if not values["title"] or not parse_date(values["event_date"]):
        return values, "Event title and date are required."
    return values, None


@app.route("/events/add", methods=["GET", "POST"])
@login_required
def add_event():
    if request.method == "POST":
        values, error = read_event_form()
        image_filename = None
        if not error:
            try:
                image_filename = save_image(request.files.get("cover_image"), "events")
            except ValueError as exc:
                error = str(exc)
        if error:
            return render_template("add_event.html", error=error, event=values), 400

        try:
            _, event_id = execute("""
                INSERT INTO events (title, description, event_date, event_time, location, organizer, cover_image)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (values["title"], values["description"], values["event_date"], values["event_time"],
                  values["location"], values["organizer"], image_filename))
        except Exception:
            remove_upload(image_filename, "events")
            raise
        flash(f"Event “{values['title']}” was created.", "success")
        return redirect(url_for("view_event", event_id=event_id))

    return render_template("add_event.html", event={})


@app.route("/events/view/<int:event_id>")
@login_required
def view_event(event_id):
    event = query_one("SELECT * FROM events WHERE id = %s", (event_id,))
    if not event:
        abort(404)
    event["status"] = event_status(event)
    photos = query_all("SELECT * FROM event_images WHERE event_id = %s ORDER BY uploaded_at DESC LIMIT 8",
                       (event_id,))
    return render_template("view_event.html", event=event, photos=photos)


@app.route("/events/edit/<int:event_id>", methods=["GET", "POST"])
@login_required
def edit_event(event_id):
    event = query_one("SELECT * FROM events WHERE id = %s", (event_id,))
    if not event:
        abort(404)

    if request.method == "POST":
        values, error = read_event_form()
        new_image = None
        if not error:
            try:
                new_image = save_image(request.files.get("cover_image"), "events")
            except ValueError as exc:
                error = str(exc)
        if error:
            values.update(id=event_id, cover_image=event["cover_image"])
            return render_template("edit_event.html", event=values, error=error), 400

        remove_cover = request.form.get("remove_cover") == "1"
        image_filename = new_image or (None if remove_cover else event["cover_image"])
        try:
            execute("""
                UPDATE events SET title = %s, description = %s, event_date = %s, event_time = %s,
                       location = %s, organizer = %s, cover_image = %s
                WHERE id = %s
            """, (values["title"], values["description"], values["event_date"], values["event_time"],
                  values["location"], values["organizer"], image_filename, event_id))
        except Exception:
            remove_upload(new_image, "events")
            raise
        if event["cover_image"] and event["cover_image"] != image_filename:
            remove_upload(event["cover_image"], "events")
        flash("Event saved.", "success")
        return redirect(url_for("view_event", event_id=event_id))

    return render_template("edit_event.html", event=event)


@app.route("/events/delete/<int:event_id>", methods=["POST"])
@login_required
def delete_event(event_id):
    event = query_one("SELECT title, cover_image FROM events WHERE id = %s", (event_id,))
    if not event:
        abort(404)
    photos = query_all("SELECT image_path FROM event_images WHERE event_id = %s", (event_id,))
    execute("DELETE FROM events WHERE id = %s", (event_id,))   # photos removed by ON DELETE CASCADE
    remove_upload(event["cover_image"], "events")
    for photo in photos:
        remove_upload(photo["image_path"], "events", "gallery")
    flash(f"Event “{event['title']}” and its photos were deleted.", "success")
    return redirect(url_for("events"))


@app.route("/events/<int:event_id>/photos", methods=["GET", "POST"])
@login_required
def manage_event_photos(event_id):
    event = query_one("SELECT * FROM events WHERE id = %s", (event_id,))
    if not event:
        abort(404)
    event["status"] = event_status(event)

    if request.method == "POST":
        if event["status"] != "Past":
            flash("Photos can be added once the event date has passed.", "error")
            return redirect(url_for("manage_event_photos", event_id=event_id))

        files = [f for f in request.files.getlist("photos") if f and f.filename]
        caption = form_text("caption", 255) or None
        if not files:
            flash("Choose at least one photo to upload.", "error")
            return redirect(url_for("manage_event_photos", event_id=event_id))

        saved = []
        connection = get_db_connection()
        try:
            with connection.cursor() as cursor:
                for photo in files:
                    filename = save_image(photo, "events", "gallery")
                    saved.append(filename)
                    cursor.execute(
                        "INSERT INTO event_images (event_id, image_path, caption) VALUES (%s, %s, %s)",
                        (event_id, f"uploads/events/gallery/{filename}", caption),
                    )
            connection.commit()
        except ValueError as exc:
            connection.rollback()
            for filename in saved:
                remove_upload(filename, "events", "gallery")
            flash(f"Upload stopped: {exc} No photos were saved.", "error")
            return redirect(url_for("manage_event_photos", event_id=event_id))
        except Exception:
            connection.rollback()
            for filename in saved:
                remove_upload(filename, "events", "gallery")
            raise
        finally:
            connection.close()

        flash(f"{len(saved)} photo{'s' if len(saved) != 1 else ''} uploaded.", "success")
        return redirect(url_for("manage_event_photos", event_id=event_id))

    photos = query_all("SELECT * FROM event_images WHERE event_id = %s ORDER BY uploaded_at DESC, id DESC",
                       (event_id,))
    return render_template("manage_event_photos.html", event=event, photos=photos)


@app.route("/events/photos/delete/<int:photo_id>", methods=["POST"])
@login_required
def delete_event_photo(photo_id):
    photo = query_one("SELECT id, event_id, image_path FROM event_images WHERE id = %s", (photo_id,))
    if not photo:
        abort(404)
    execute("DELETE FROM event_images WHERE id = %s", (photo_id,))
    remove_upload(photo["image_path"], "events", "gallery")
    flash("Photo deleted.", "success")
    return redirect(url_for("manage_event_photos", event_id=photo["event_id"]))


# =========================================================
# PRODUCTS
# =========================================================

@app.route("/products")
@login_required
def products():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    where, params = " WHERE 1=1 ", []
    if search:
        where += " AND (p.product_name LIKE %s OR p.category LIKE %s) "
        params += [f"%{search}%"] * 2
    if status in PRODUCT_STATUSES:
        where += " AND p.status = %s "
        params.append(status)
    else:
        status = ""

    product_rows = query_all(f"""
        SELECT p.*,
               (SELECT COUNT(*) FROM supply_requests sr WHERE sr.product_id = p.id) AS request_count
        FROM products p {where}
        ORDER BY p.id DESC
    """, params)
    stats = query_one("""
        SELECT COUNT(*) AS total,
               COALESCE(SUM(status = 'Available'), 0) AS available,
               COALESCE(SUM(status != 'Available'), 0) AS unavailable,
               COALESCE(SUM(quantity), 0) AS quantity
        FROM products
    """)
    return render_template(
        "products.html",
        products=product_rows,
        total_products=stats["total"],
        available_products=stats["available"],
        unavailable_products=stats["unavailable"],
        total_quantity=stats["quantity"],
        search=search,
        status=status,
        statuses=PRODUCT_STATUSES,
    )


def read_product_form():
    values = {
        "product_name": form_text("product_name", 150),
        "category": form_text("category", 100),
        "description": form_text("description"),
        "unit": form_text("unit", 30),
        "status": form_text("status") if form_text("status") in PRODUCT_STATUSES else "Available",
    }
    if not values["product_name"]:
        return values, "Product name is required."
    try:
        values["quantity"] = to_decimal(request.form.get("quantity"), Decimal(0))
        values["price"] = to_decimal(request.form.get("price"), Decimal(0))
    except ValueError:
        return values, "Quantity and price must be positive numbers."
    return values, None


@app.route("/products/add", methods=["GET", "POST"])
@login_required
def add_product():
    if request.method == "POST":
        values, error = read_product_form()
        image = None
        if not error:
            try:
                image = save_image(request.files.get("image"), "products")
            except ValueError as exc:
                error = str(exc)
        if error:
            return render_template("add_product.html", error=error, product=values,
                                   units=PRODUCT_UNITS, statuses=PRODUCT_STATUSES), 400
        _, product_id = execute("""
            INSERT INTO products (product_name, category, description, quantity, unit, price, status, image)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (values["product_name"], values["category"], values["description"], values["quantity"],
              values["unit"], values["price"], values["status"], image))
        flash(f"{values['product_name']} was added.", "success")
        return redirect(url_for("view_product", product_id=product_id))

    return render_template("add_product.html", product={}, units=PRODUCT_UNITS, statuses=PRODUCT_STATUSES)


@app.route("/products/view/<int:product_id>")
@login_required
def view_product(product_id):
    product = query_one("SELECT * FROM products WHERE id = %s", (product_id,))
    if not product:
        abort(404)
    requests_ = query_all("""
        SELECT * FROM supply_requests WHERE product_id = %s
        ORDER BY created_at DESC LIMIT 10
    """, (product_id,))
    return render_template("view_product.html", product=product, supply_requests=requests_)


@app.route("/products/edit/<int:product_id>", methods=["GET", "POST"])
@login_required
def edit_product(product_id):
    product = query_one("SELECT * FROM products WHERE id = %s", (product_id,))
    if not product:
        abort(404)

    if request.method == "POST":
        values, error = read_product_form()
        new_image = None
        if not error:
            try:
                new_image = save_image(request.files.get("image"), "products")
            except ValueError as exc:
                error = str(exc)
        if error:
            values.update(id=product_id, image=product["image"])
            return render_template("edit_product.html", error=error, product=values,
                                   units=PRODUCT_UNITS, statuses=PRODUCT_STATUSES), 400

        remove_image = request.form.get("remove_image") == "1"
        image = new_image or (None if remove_image else product["image"])
        execute("""
            UPDATE products SET product_name = %s, category = %s, description = %s, quantity = %s,
                   unit = %s, price = %s, status = %s, image = %s
            WHERE id = %s
        """, (values["product_name"], values["category"], values["description"], values["quantity"],
              values["unit"], values["price"], values["status"], image, product_id))
        if product["image"] and product["image"] != image:
            remove_upload(product["image"], "products")
        flash("Product saved.", "success")
        return redirect(url_for("view_product", product_id=product_id))

    return render_template("edit_product.html", product=product, units=PRODUCT_UNITS, statuses=PRODUCT_STATUSES)


@app.route("/products/delete/<int:product_id>", methods=["POST"])
@login_required
def delete_product(product_id):
    product = query_one("SELECT product_name, image FROM products WHERE id = %s", (product_id,))
    if not product:
        abort(404)
    execute("DELETE FROM products WHERE id = %s", (product_id,))
    remove_upload(product["image"], "products")
    flash(f"{product['product_name']} and its supply requests were deleted.", "success")
    return redirect(url_for("products"))


# =========================================================
# SUPPLY REQUESTS
# =========================================================

@app.route("/supply-requests")
@login_required
def supply_requests():
    status = request.args.get("status", "").strip()
    search = request.args.get("search", "").strip()
    where, params = " WHERE 1=1 ", []
    if status in SUPPLY_STATUSES:
        where += " AND sr.status = %s "
        params.append(status)
    else:
        status = ""
    if search:
        where += " AND (sr.customer_name LIKE %s OR sr.customer_phone LIKE %s OR p.product_name LIKE %s) "
        params += [f"%{search}%"] * 3

    rows = query_all(f"""
        SELECT sr.*, p.product_name, p.unit
        FROM supply_requests sr
        JOIN products p ON sr.product_id = p.id
        {where}
        ORDER BY sr.created_at DESC, sr.id DESC
    """, params)
    counts = {r["status"]: r["n"] for r in query_all(
        "SELECT status, COUNT(*) AS n FROM supply_requests GROUP BY status")}
    return render_template("supply_requests.html", supply_requests=rows, status=status,
                           search=search, statuses=SUPPLY_STATUSES, counts=counts)


@app.route("/supply-requests/<int:request_id>/status", methods=["POST"])
@login_required
def update_supply_request_status(request_id):
    new_status = form_text("status")
    if new_status not in SUPPLY_STATUSES:
        abort(400)
    rowcount, _ = execute("UPDATE supply_requests SET status = %s WHERE id = %s", (new_status, request_id))
    if rowcount == 0 and not query_one("SELECT id FROM supply_requests WHERE id = %s", (request_id,)):
        abort(404)
    flash(f"Supply request marked as {new_status}.", "success")
    return redirect(safe_next("supply_requests"))


# =========================================================
# ADVERTISEMENTS
# =========================================================

@app.route("/advertisements")
@login_required
def advertisements():
    ads = query_all("""
        SELECT a.*, p.product_name
        FROM advertisements a
        LEFT JOIN products p ON a.product_id = p.id
        ORDER BY a.created_at DESC
    """)
    today = date.today()
    for ad in ads:
        if ad["status"] != "Active":
            ad["live"] = "Inactive"
        elif ad["start_date"] > today:
            ad["live"] = "Scheduled"
        elif ad["end_date"] < today:
            ad["live"] = "Expired"
        else:
            ad["live"] = "Showing"
    return render_template("advertisements.html", advertisements=ads)


def read_ad_form():
    values = {
        "title": form_text("title", 200),
        "product_id": request.form.get("product_id") or None,
        "description": form_text("description"),
        "contact": form_text("contact", 150),
        "start_date": request.form.get("start_date", "").strip(),
        "end_date": request.form.get("end_date", "").strip(),
        "status": "Inactive" if form_text("status") == "Inactive" else "Active",
    }
    if not values["title"]:
        return values, "Advertisement title is required."
    start, end = parse_date(values["start_date"]), parse_date(values["end_date"])
    if not start or not end:
        return values, "Start date and end date are required."
    if end < start:
        return values, "End date cannot be before the start date."
    try:
        values["price"] = to_decimal(request.form.get("price"), Decimal(0))
        if values["product_id"]:
            values["product_id"] = int(values["product_id"])
    except ValueError:
        return values, "Price must be a positive number."
    return values, None


@app.route("/advertisements/add", methods=["GET", "POST"])
@login_required
def add_advertisement():
    product_list = query_all("SELECT id, product_name, price FROM products ORDER BY product_name")
    if request.method == "POST":
        values, error = read_ad_form()
        image = None
        if not error:
            try:
                image = save_image(request.files.get("image"))
            except ValueError as exc:
                error = str(exc)
        if error:
            return render_template("add_advertisement.html", products=product_list, error=error, ad=values), 400
        _, ad_id = execute("""
            INSERT INTO advertisements (title, product_id, image, description, price, contact,
                                        start_date, end_date, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (values["title"], values["product_id"], image, values["description"], values["price"],
              values["contact"], values["start_date"], values["end_date"], values["status"]))
        flash("Advertisement created.", "success")
        return redirect(url_for("view_advertisement", advertisement_id=ad_id))

    today = date.today()
    return render_template("add_advertisement.html", products=product_list,
                           ad={"start_date": today.isoformat(),
                               "end_date": (today + timedelta(days=30)).isoformat()})


@app.route("/advertisements/view/<int:advertisement_id>")
@login_required
def view_advertisement(advertisement_id):
    ad = query_one("""
        SELECT a.*, p.product_name
        FROM advertisements a LEFT JOIN products p ON a.product_id = p.id
        WHERE a.id = %s
    """, (advertisement_id,))
    if not ad:
        abort(404)
    return render_template("view_advertisement.html", advertisement=ad)


@app.route("/advertisements/edit/<int:advertisement_id>", methods=["GET", "POST"])
@login_required
def edit_advertisement(advertisement_id):
    ad = query_one("SELECT * FROM advertisements WHERE id = %s", (advertisement_id,))
    if not ad:
        abort(404)
    product_list = query_all("SELECT id, product_name FROM products ORDER BY product_name")

    if request.method == "POST":
        values, error = read_ad_form()
        new_image = None
        if not error:
            try:
                new_image = save_image(request.files.get("image"))
            except ValueError as exc:
                error = str(exc)
        if error:
            values.update(id=advertisement_id, image=ad["image"])
            return render_template("edit_advertisement.html", advertisement=values,
                                   products=product_list, error=error), 400
        image = new_image or ad["image"]
        execute("""
            UPDATE advertisements SET title = %s, product_id = %s, image = %s, description = %s,
                   price = %s, contact = %s, start_date = %s, end_date = %s, status = %s
            WHERE id = %s
        """, (values["title"], values["product_id"], image, values["description"], values["price"],
              values["contact"], values["start_date"], values["end_date"], values["status"],
              advertisement_id))
        if new_image and ad["image"]:
            remove_upload(ad["image"])
        flash("Advertisement saved.", "success")
        return redirect(url_for("view_advertisement", advertisement_id=advertisement_id))

    return render_template("edit_advertisement.html", advertisement=ad, products=product_list)


@app.route("/advertisements/delete/<int:advertisement_id>", methods=["POST"])
@login_required
def delete_advertisement(advertisement_id):
    ad = query_one("SELECT title, image FROM advertisements WHERE id = %s", (advertisement_id,))
    if not ad:
        abort(404)
    execute("DELETE FROM advertisements WHERE id = %s", (advertisement_id,))
    remove_upload(ad["image"])
    flash(f"Advertisement “{ad['title']}” was deleted.", "success")
    return redirect(url_for("advertisements"))


# =========================================================
# MEMBERSHIP APPLICATIONS (ADMIN)
# =========================================================

def application_filters():
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    payment_status = request.args.get("payment_status", "").strip()
    if status not in APPLICATION_STATUSES:
        status = ""
    if payment_status not in PAYMENT_STATUSES:
        payment_status = ""
    where, params = " WHERE 1 = 1 ", []
    if search:
        where += " AND (full_name LIKE %s OR phone LIKE %s OR application_number LIKE %s) "
        params.extend([f"%{search}%"] * 3)
    if status:
        where += " AND status = %s "
        params.append(status)
    if payment_status:
        where += " AND payment_status = %s "
        params.append(payment_status)
    return search, status, payment_status, where, params


@app.route("/membership-applications")
@login_required
def membership_applications():
    search, status, payment_status, where, params = application_filters()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 10

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COUNT(*) AS total_applications,
                    COALESCE(SUM(status = 'Pending'), 0) AS pending_count,
                    COALESCE(SUM(status = 'Under Review'), 0) AS under_review_count,
                    COALESCE(SUM(status = 'Approved'), 0) AS approved_count,
                    COALESCE(SUM(status = 'Rejected'), 0) AS rejected_count,
                    COALESCE(SUM(payment_status = 'Verified'), 0) AS verified_count,
                    COALESCE(SUM(payment_status = 'Unverified'), 0) AS unverified_count,
                    COALESCE(SUM(registered_member_id IS NOT NULL), 0) AS registered_count
                FROM membership_applications
            """)
            stats = cursor.fetchone()

            cursor.execute("SELECT COUNT(*) AS total FROM membership_applications" + where, params)
            total = cursor.fetchone()["total"]
            total_pages = max(1, (total + per_page - 1) // per_page)
            page = min(page, total_pages)

            cursor.execute(
                "SELECT * FROM membership_applications" + where +
                " ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                params + [per_page, (page - 1) * per_page],
            )
            applications = cursor.fetchall()
    finally:
        connection.close()

    return render_template(
        "membership_applications.html",
        applications=applications,
        search=search,
        selected_status=status,
        selected_payment_status=payment_status,
        page=page,
        total_pages=total_pages,
        total=total,
        per_page=per_page,
        stats=stats,
        statuses=APPLICATION_STATUSES,
    )


@app.route("/membership-applications/export")
@login_required
def export_membership_applications():
    _, _, _, where, params = application_filters()
    rows = query_all("""
        SELECT application_number, full_name, phone, email, farm_type, shares_requested,
               total_amount, status, payment_status, created_at
        FROM membership_applications""" + where + " ORDER BY created_at DESC, id DESC", params)
    header = ["Application Number", "Full Name", "Phone", "Email", "Farm Type", "Shares Requested",
              "Total Amount (UGX)", "Application Status", "Payment Status", "Application Date"]
    data = [[csv_safe(r["application_number"]), csv_safe(r["full_name"]), csv_safe(r["phone"]),
             csv_safe(r["email"]), csv_safe(r["farm_type"]), r["shares_requested"], r["total_amount"],
             csv_safe(r["status"]), csv_safe(r["payment_status"]), csv_safe(r["created_at"])] for r in rows]
    return csv_response(data, header, "membership_applications.csv")


@app.route("/membership-applications/<int:application_id>/details")
@login_required
def membership_application_details(application_id):
    application = query_one("""
        SELECT a.*, m.membership_number
        FROM membership_applications a
        LEFT JOIN members m ON a.registered_member_id = m.id
        WHERE a.id = %s
    """, (application_id,))
    if not application:
        flash("Membership application not found.", "error")
        return redirect(url_for("membership_applications"))
    history = query_all("""
        SELECT action_type, old_value, new_value, remarks, changed_by, changed_at
        FROM membership_application_history
        WHERE application_id = %s
        ORDER BY changed_at DESC, id DESC
    """, (application_id,))
    return render_template("membership_application_details.html", application=application,
                           history=history, statuses=APPLICATION_STATUSES)


def add_history(cursor, application_id, action, old, new, remarks):
    cursor.execute("""
        INSERT INTO membership_application_history
            (application_id, action_type, old_value, new_value, remarks, changed_by)
        VALUES (%s, %s, %s, %s, %s, %s)
    """, (application_id, action, old, new, remarks, str(session.get("user", "Unknown"))))


@app.route("/membership-applications/<int:application_id>/status", methods=["POST"])
@login_required
def update_membership_application_status(application_id):
    back = safe_next("membership_applications")
    new_status = form_text("status")
    rejection_reason = form_text("rejection_reason")

    if new_status not in APPLICATION_STATUSES:
        abort(400)
    if new_status == "Rejected":
        if not rejection_reason:
            flash("Give a reason before rejecting an application.", "error")
            return redirect(back)
        if len(rejection_reason) > 1000:
            flash("The rejection reason must be 1000 characters or fewer.", "error")
            return redirect(back)
    else:
        rejection_reason = None

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT application_number, status, rejection_reason, registered_member_id
                FROM membership_applications WHERE id = %s FOR UPDATE
            """, (application_id,))
            application = cursor.fetchone()
            if application is None:
                connection.rollback()
                abort(404)
            if application["registered_member_id"] is not None:
                connection.rollback()
                flash("This applicant is already a registered member, so the status can no longer change.", "error")
                return redirect(back)
            if application["status"] == new_status and application["rejection_reason"] == rejection_reason:
                connection.rollback()
                flash("Nothing changed.", "info")
                return redirect(back)

            cursor.execute("""
                UPDATE membership_applications SET status = %s, rejection_reason = %s WHERE id = %s
            """, (new_status, rejection_reason, application_id))
            add_history(
                cursor, application_id, "Status Updated", application["status"], new_status,
                rejection_reason if new_status == "Rejected"
                else ("Rejection reason cleared." if application["rejection_reason"] else None),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    flash(f"{application['application_number']} is now {new_status}.", "success")
    return redirect(back)


@app.route("/membership-applications/<int:application_id>/payment", methods=["POST"])
@login_required
def update_membership_payment(application_id):
    back = safe_next("membership_applications")
    new_status = form_text("payment_status")
    if new_status not in PAYMENT_STATUSES:
        abort(400)

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT application_number, payment_status, registered_member_id
                FROM membership_applications WHERE id = %s FOR UPDATE
            """, (application_id,))
            application = cursor.fetchone()
            if application is None:
                connection.rollback()
                abort(404)
            if application["payment_status"] == new_status:
                connection.rollback()
                flash(f"Payment is already {new_status}.", "info")
                return redirect(back)
            if application["registered_member_id"] is not None and new_status == "Unverified":
                connection.rollback()
                flash("This applicant is already registered, so payment can't be marked unverified.", "error")
                return redirect(back)

            cursor.execute("UPDATE membership_applications SET payment_status = %s WHERE id = %s",
                           (new_status, application_id))
            add_history(cursor, application_id, "Payment Updated", application["payment_status"],
                        new_status, "Payment verification status changed.")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    flash(f"Payment for {application['application_number']} marked {new_status}.", "success")
    return redirect(back)


@app.route("/membership-applications/<int:application_id>/register", methods=["POST"])
@login_required
def register_approved_member(application_id):
    back = safe_next("membership_applications")
    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT * FROM membership_applications WHERE id = %s FOR UPDATE",
                           (application_id,))
            application = cursor.fetchone()
            if not application:
                connection.rollback()
                abort(404)

            problem = None
            if application["status"] != "Approved":
                problem = "Approve the application before registering the member."
            elif application["payment_status"] != "Verified":
                problem = "Verify the payment before registering the member."
            elif application["registered_member_id"] is not None:
                problem = "This applicant is already registered."
            normalized_phone = normalize_ugandan_phone(application["phone"])
            if not problem and normalized_phone is None:
                problem = "The applicant's phone number is not a valid Ugandan mobile number."
            if problem:
                connection.rollback()
                flash(problem, "error")
                return redirect(back)

            # Same person already a member? Compare phones in their tidy 07XXXXXXXX
            # form (so +256 772 123456 matches 0772123456) and emails ignoring case.
            email = (application["email"] or "").strip().lower()
            cursor.execute("SELECT id, membership_number, phone, email FROM members")
            existing = next((
                m for m in cursor.fetchall()
                if normalize_ugandan_phone(m["phone"]) == normalized_phone
                or (email and (m["email"] or "").strip().lower() == email)
            ), None)
            if existing:
                connection.rollback()
                flash("Registration stopped: a member with the same phone or email already exists "
                      f"({existing['membership_number']}). Check before registering.", "error")
                return redirect(back)

            membership_number = f"PEL-M-{application_id:06d}"
            cursor.execute("""
                INSERT INTO members (membership_number, full_name, phone, email, date_joined,
                    membership_status, membership_fee, share_capital, number_of_shares, main_crop)
                VALUES (%s, %s, %s, %s, CURDATE(), 'Active', %s, %s, %s, %s)
            """, (membership_number, application["full_name"], normalized_phone, application["email"],
                  REGISTRATION_FEE, application["shares_requested"] * SHARE_VALUE,
                  application["shares_requested"], application["farm_type"]))
            member_id = cursor.lastrowid

            cursor.execute("UPDATE membership_applications SET registered_member_id = %s WHERE id = %s",
                           (member_id, application_id))
            add_history(cursor, application_id, "Member Registered", "Not Registered",
                        membership_number, "Applicant registered as an official cooperative member.")
        connection.commit()
    except IntegrityError:
        connection.rollback()
        flash("Registration stopped: that membership number is already in use.", "error")
        return redirect(back)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    flash(f"Member registered. Membership number: {membership_number}", "success")
    return redirect(back)


# =========================================================
# CONTACT MESSAGES (ADMIN)
# =========================================================

@app.route("/messages")
@login_required
def contact_messages():
    rows = query_all("SELECT * FROM contact_messages ORDER BY created_at DESC, id DESC")
    return render_template("messages.html", messages=rows)


@app.route("/messages/<int:message_id>/read", methods=["POST"])
@login_required
def mark_message(message_id):
    is_read = 1 if request.form.get("is_read", "1") == "1" else 0
    execute("UPDATE contact_messages SET is_read = %s WHERE id = %s", (is_read, message_id))
    return redirect(url_for("contact_messages"))


@app.route("/messages/<int:message_id>/delete", methods=["POST"])
@login_required
def delete_message(message_id):
    execute("DELETE FROM contact_messages WHERE id = %s", (message_id,))
    flash("Message deleted.", "success")
    return redirect(url_for("contact_messages"))


# =========================================================
# SETTINGS (PASSWORD + ADMIN ACCOUNTS)
# =========================================================

@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "password":
            admin = query_one("SELECT password_hash FROM admin_users WHERE id = %s", (session["admin_id"],))
            current = request.form.get("current_password", "")
            new = request.form.get("new_password", "")
            confirm = request.form.get("confirm_password", "")
            if not admin or not check_password_hash(admin["password_hash"], current):
                flash("Your current password is wrong.", "error")
            elif len(new) < 8:
                flash("The new password must have at least 8 characters.", "error")
            elif new != confirm:
                flash("The two new passwords do not match.", "error")
            else:
                execute("UPDATE admin_users SET password_hash = %s WHERE id = %s",
                        (generate_password_hash(new), session["admin_id"]))
                flash("Password changed.", "success")

        elif action == "add_admin":
            username = form_text("username", 100)
            full_name = form_text("full_name", 150)
            password = request.form.get("password", "")
            if not re.fullmatch(r"[A-Za-z0-9_.-]{3,100}", username or ""):
                flash("Username needs 3+ letters or numbers, with no spaces.", "error")
            elif not full_name:
                flash("Enter the person's full name.", "error")
            elif len(password) < 8:
                flash("Their password must have at least 8 characters.", "error")
            else:
                try:
                    execute("INSERT INTO admin_users (username, password_hash, full_name, role) VALUES (%s, %s, %s, 'Admin')",
                            (username, generate_password_hash(password), full_name))
                    flash(f"Account “{username}” created.", "success")
                except IntegrityError:
                    flash(f"The username “{username}” is already taken.", "error")

        elif action == "toggle_admin":
            admin_id = request.form.get("admin_id", type=int)
            if admin_id == session.get("admin_id"):
                flash("You can't switch off your own account.", "error")
            else:
                execute("UPDATE admin_users SET is_active = 1 - is_active WHERE id = %s", (admin_id,))
                flash("Account updated.", "success")

        return redirect(url_for("settings"))

    admins = query_all("SELECT id, username, full_name, role, is_active, last_login, created_at FROM admin_users ORDER BY id")
    return render_template("settings.html", admins=admins)


# =========================================================
# PUBLIC WEBSITE
# =========================================================

@app.route("/")
@app.route("/public")
def public_home():
    ads = query_all("""
        SELECT a.*, p.product_name
        FROM advertisements a LEFT JOIN products p ON a.product_id = p.id
        WHERE a.status = 'Active' AND a.start_date <= CURDATE() AND a.end_date >= CURDATE()
        ORDER BY a.created_at DESC
    """)
    upcoming = query_all("""
        SELECT id, title, event_date, event_time, location FROM events
        WHERE event_date >= CURDATE() ORDER BY event_date, event_time LIMIT 3
    """)
    product_rows = query_all("""
        SELECT id, product_name, price, unit, image FROM products
        WHERE status = 'Available' ORDER BY created_at DESC LIMIT 4
    """)
    return render_template("public/index.html", advertisements=ads, upcoming_events=upcoming,
                           products=product_rows)


@app.route("/public/about")
def public_about():
    return render_template("public/about.html")


@app.route("/public/products")
def public_products():
    product_rows = query_all("SELECT * FROM products WHERE status = 'Available' ORDER BY created_at DESC")
    return render_template("public/products.html", products=product_rows)


@app.route("/public/products/request/<int:product_id>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def public_supply_request(product_id):
    product = query_one("SELECT id, product_name, unit, price, status, image FROM products WHERE id = %s",
                        (product_id,))
    if not product:
        abort(404)
    if product["status"] != "Available":
        return render_template("public/supply_request.html", product=product, unavailable=True, form={})

    if request.method == "POST":
        form = {
            "customer_name": form_text("customer_name"),
            "customer_phone": form_text("customer_phone"),
            "customer_email": form_text("customer_email"),
            "quantity_requested": form_text("quantity_requested"),
            "message": form_text("message", 2000),
        }
        error = None
        quantity = None
        if not form["customer_name"] or not form["customer_phone"]:
            error = "Enter your name and phone number so we can reach you."
        elif len(form["customer_name"]) > 150 or len(form["customer_phone"]) > 30:
            error = "Your name or phone number is too long."
        elif form["customer_email"] and (len(form["customer_email"]) > 150 or not valid_email(form["customer_email"])):
            error = "Enter a valid email address, or leave it empty."
        else:
            try:
                quantity = to_decimal(form["quantity_requested"], None)
                if quantity is not None and (quantity <= 0 or quantity > Decimal("9999999999.99")):
                    raise ValueError
            except ValueError:
                error = "Quantity must be a number above zero."
        if error:
            return render_template("public/supply_request.html", product=product, error=error, form=form), 400

        execute("""
            INSERT INTO supply_requests (product_id, customer_name, customer_phone, customer_email,
                quantity_requested, message, request_method, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'Website', 'Pending')
        """, (product_id, form["customer_name"], form["customer_phone"], form["customer_email"] or None,
              quantity, form["message"]))
        send_notification_email(
            f"New supply request: {product['product_name']}",
            f"{form['customer_name']} ({form['customer_phone']}) asked for "
            f"{form['quantity_requested'] or 'an unspecified amount of'} {product['unit'] or ''} "
            f"{product['product_name']}.\n\n{form['message']}",
        )
        return render_template("public/supply_request.html", product=product, submitted=True, form=form)

    return render_template("public/supply_request.html", product=product, form={})


@app.route("/public/membership")
def public_membership():
    return render_template("public/membership.html")


@app.route("/membership/print-form")
def print_membership_form():
    return render_template("public/membership-form.html")


@app.route("/public/membership/apply", methods=["POST"])
@limiter.limit("20 per hour")
def submit_membership_application():
    full_name = form_text("full_name")
    email = form_text("email")
    phone = form_text("phone")
    farm_type = form_text("farm_type")

    if not full_name or not phone or not farm_type:
        return jsonify(success=False, message="Fill in your name, phone number and main crop."), 400
    if len(full_name) > 150 or len(farm_type) > 150:
        return jsonify(success=False, message="One of the fields is too long."), 400
    if email and (len(email) > 150 or not valid_email(email)):
        return jsonify(success=False, message="Enter a valid email address, or leave it empty."), 400

    normalized_phone = normalize_ugandan_phone(phone)
    if not normalized_phone:
        return jsonify(success=False, message="Enter a Ugandan mobile number, for example 0772 123456."), 400

    try:
        shares = int(request.form.get("shares_requested", ""))
    except ValueError:
        return jsonify(success=False, message="Number of shares must be a whole number."), 400
    if not 1 <= shares <= MAX_SHARES:
        return jsonify(success=False, message=f"Choose between 1 and {MAX_SHARES} shares."), 400

    total_amount = REGISTRATION_FEE + shares * SHARE_VALUE

    connection = get_db_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                INSERT INTO membership_applications
                    (full_name, email, phone, farm_type, shares_requested, total_amount)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (full_name, email or None, normalized_phone, farm_type, shares, total_amount))
            application_id = cursor.lastrowid
            application_number = f"PEL-{application_id:06d}"
            cursor.execute("UPDATE membership_applications SET application_number = %s WHERE id = %s",
                           (application_number, application_id))
        connection.commit()
    except Exception:
        connection.rollback()
        app.logger.exception("Membership application failed")
        return jsonify(success=False, message="Your application could not be saved. Please try again."), 500
    finally:
        connection.close()

    send_notification_email(
        f"New membership application {application_number}",
        f"{full_name} ({normalized_phone}) applied for {shares} share(s). Main crop: {farm_type}. "
        f"Amount due: UGX {total_amount:,}.",
    )
    return jsonify(success=True, message="Application submitted.", application_number=application_number,
                   total_amount=total_amount), 201


@app.route("/membership/check-status", methods=["POST"])
@limiter.limit("10 per minute; 40 per hour")
def check_membership_status():
    reference = form_text("reference").upper()
    normalized_phone = normalize_ugandan_phone(form_text("phone"))

    if not re.fullmatch(r"PEL-\d{6}", reference) or not normalized_phone:
        return jsonify(success=False, message="Check the reference (like PEL-000007) and phone number."), 400

    application = query_one("""
        SELECT application_number, status, phone, payment_status, registered_member_id
        FROM membership_applications WHERE application_number = %s LIMIT 1
    """, (reference,))

    if not application or normalize_ugandan_phone(application["phone"]) != normalized_phone:
        return jsonify(success=False, message="No application matches that reference and phone number."), 404

    return jsonify(
        success=True,
        application_number=application["application_number"],
        status=application["status"],
        payment_status=application["payment_status"],
        registered=application["registered_member_id"] is not None,
    )


@app.route("/public/news")
def public_news():
    all_events = query_all("SELECT * FROM events ORDER BY event_date DESC, event_time DESC")
    today = date.today()
    upcoming = sorted([e for e in all_events if e["event_date"] >= today], key=lambda e: e["event_date"])
    past = [e for e in all_events if e["event_date"] < today]
    gallery_ids = {r["event_id"] for r in query_all("SELECT DISTINCT event_id FROM event_images")}
    return render_template("public/news.html", events=all_events, upcoming=upcoming, past=past,
                           gallery_ids=gallery_ids, current_date=today)


@app.route("/public/gallery")
def public_gallery():
    gallery_events = query_all("""
        SELECT e.id, e.title, e.event_date, e.description, e.cover_image,
               COUNT(ei.id) AS photo_count,
               MIN(ei.image_path) AS first_photo
        FROM events e
        INNER JOIN event_images ei ON ei.event_id = e.id
        WHERE e.event_date < CURDATE()
        GROUP BY e.id, e.title, e.event_date, e.description, e.cover_image
        ORDER BY e.event_date DESC
    """)
    return render_template("public/gallery.html", events=gallery_events)


@app.route("/public/gallery/<int:event_id>")
def public_event_photos(event_id):
    event = query_one("SELECT id, title, event_date, location, description FROM events WHERE id = %s AND event_date < CURDATE()",
                      (event_id,))
    if not event:
        abort(404)
    photos = query_all("""
        SELECT id, image_path, caption FROM event_images
        WHERE event_id = %s ORDER BY uploaded_at DESC, id DESC
    """, (event_id,))
    return render_template("public/event_photos.html", event=event, photos=photos)


@app.route("/contact", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def public_contact():
    if request.method == "POST":
        full_name = form_text("full_name", 150)
        email = form_text("email", 150)
        phone = form_text("phone", 30)
        message = form_text("message", 5000)
        if not full_name or not message:
            return jsonify(success=False, message="Enter your name and a message."), 400
        if not email and not phone:
            return jsonify(success=False, message="Give us an email or phone number so we can reply."), 400
        if email and not valid_email(email):
            return jsonify(success=False, message="Enter a valid email address."), 400
        execute("INSERT INTO contact_messages (full_name, email, phone, message) VALUES (%s, %s, %s, %s)",
                (full_name, email or None, phone or None, message))
        send_notification_email(f"Website message from {full_name}",
                                f"From: {full_name}\nEmail: {email}\nPhone: {phone}\n\n{message}")
        return jsonify(success=True, message="Message sent. We will reply soon.")
    return render_template("public/contact.html")


# =========================================================
# RUN (development). For daily use run run_server.py / start.bat
# =========================================================

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=os.environ.get("FLASK_DEBUG") == "1")
