"""
Create an extra administrator account from the command line.
(You can also do this in the system under Settings.)

    .venv\Scripts\python.exe create_admin.py
"""
import getpass
import os

import pymysql
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

username = input("Admin username: ").strip()
full_name = input("Full name: ").strip()
password = getpass.getpass("Password (8+ characters): ")

if not username or not full_name:
    raise SystemExit("Username and full name are required.")
if len(password) < 8:
    raise SystemExit("Password must have at least 8 characters.")

connection = pymysql.connect(
    host=os.environ.get("DB_HOST", "localhost"),
    port=int(os.environ.get("DB_PORT", "3306") or 3306),
    user=os.environ.get("DB_USER", "root"),
    password=os.environ.get("DB_PASSWORD", ""),
    database=os.environ.get("DB_NAME", "pur_en_lonyo"),
)
try:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO admin_users (username, password_hash, full_name, role) VALUES (%s, %s, %s, 'Admin')",
            (username, generate_password_hash(password), full_name),
        )
    connection.commit()
    print("Administrator account created.")
except pymysql.err.IntegrityError:
    print("That username already exists.")
finally:
    connection.close()
