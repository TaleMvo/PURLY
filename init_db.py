"""
Create (or update) the pur_en_lonyo database in XAMPP's MySQL.
Safe to run any time: it never deletes data. start.bat runs it automatically.

    python init_db.py
"""
import os
import re
import sys

import pymysql
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DB_NAME = os.environ.get("DB_NAME", "pur_en_lonyo")


def statements(sql_text):
    sql_text = "\n".join(line for line in sql_text.splitlines() if not line.strip().startswith("--"))
    for part in re.split(r";\s*\n", sql_text):
        part = part.strip().rstrip(";").strip()
        if part:
            yield part


def main():
    with open(os.path.join(BASE_DIR, "database.sql"), encoding="utf-8") as fh:
        sql = fh.read()
    # Allow a different database name from .env
    sql = sql.replace("pur_en_lonyo", DB_NAME)

    ssl = {}
    if os.environ.get("DB_SSL", "0") == "1":
        ca = os.environ.get("DB_SSL_CA", "").strip()
        if not ca:
            import certifi
            ca = certifi.where()
        ssl = {"ssl_ca": ca, "ssl_verify_cert": True, "ssl_verify_identity": True}

    try:
        connection = pymysql.connect(
            **ssl,
            host=os.environ.get("DB_HOST", "localhost"),
            port=int(os.environ.get("DB_PORT", "3306") or 3306),
            user=os.environ.get("DB_USER", "root"),
            password=os.environ.get("DB_PASSWORD", ""),
            charset="utf8mb4",
            connect_timeout=5,
        )
    except pymysql.err.OperationalError as exc:
        print()
        print("  Could not connect to MySQL.")
        print("  -> Open the XAMPP Control Panel and press Start next to MySQL, then try again.")
        print(f"  ({exc})")
        sys.exit(1)

    try:
        with connection.cursor() as cursor:
            for statement in statements(sql):
                # MySQL 8 doesn't understand "ADD COLUMN IF NOT EXISTS" (MariaDB/TiDB do),
                # so check for the column ourselves.
                m = re.match(r"ALTER TABLE (\w+) ADD COLUMN IF NOT EXISTS (\w+) (.+)", statement, re.S)
                if m:
                    table, column, definition = m.groups()
                    cursor.execute(
                        "SELECT COUNT(*) FROM information_schema.columns "
                        "WHERE table_schema = DATABASE() AND table_name = %s AND column_name = %s",
                        (table, column),
                    )
                    if cursor.fetchone()[0] == 0:
                        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                    continue
                cursor.execute(statement)
        connection.commit()
    finally:
        connection.close()

    print(f"  Database '{DB_NAME}' is ready.")


if __name__ == "__main__":
    main()
