
import os
import subprocess
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
import logging

load_dotenv(Path(__file__).resolve().parent / ".env")

# Database configuration (XAMPP defaults if .env is empty)
db_host = os.environ.get("DB_HOST", "localhost")
db_user = os.environ.get("DB_USER", "root")
db_password = os.environ.get("DB_PASSWORD", "")
db_name = os.environ.get("DB_NAME", "pur_en_lonyo")

# Backup utility: XAMPP's mysqldump (change MYSQLDUMP in .env if XAMPP is elsewhere)
mysqldump = os.environ.get("MYSQLDUMP", r"C:\xampp\mysql\bin\mysqldump.exe")

# Store backups outside the website folder
backup_folder = Path.home() / "Documents" / "PurEnLonyo_Backups"
backup_folder.mkdir(parents=True, exist_ok=True)


# Configure backup logging
log_file = backup_folder / "backup.log"

logging.basicConfig(
    filename=str(log_file),
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


# Unique backup filename
timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
backup_file = backup_folder / f"{db_name}_{timestamp}.sql"

# Build command
command = [
    mysqldump,
    "--host=" + db_host,
    "--user=" + db_user,
    "--single-transaction",
    "--routines",
    "--triggers",
    "--events",
    "--result-file=" + str(backup_file),
    db_name
]

# Avoid placing the password in command-line arguments
env = os.environ.copy()
env["MYSQL_PWD"] = db_password

try:
    subprocess.run(
        command,
        env=env,
        check=True,
        capture_output=True,
        text=True
    )

    if backup_file.stat().st_size == 0:
        raise RuntimeError("Backup file is empty.")

    print("DATABASE BACKUP SUCCESSFUL")
    print(f"Backup saved to: {backup_file}")
    
    logging.info(
        "Backup successful: %s (%s bytes)",
        backup_file.name,
        backup_file.stat().st_size
    )
    
    # Remove SQL backups older than 30 days
    from datetime import timedelta

    cutoff_date = datetime.now() - timedelta(days=30)
    deleted_count = 0

    for old_backup in backup_folder.glob(
        f"{db_name}_*.sql"
    ):
        if old_backup == backup_file:
            continue

        modified_time = datetime.fromtimestamp(
            old_backup.stat().st_mtime
        )

        if modified_time < cutoff_date:
            old_backup.unlink()
            deleted_count += 1

    print(f"Old backups removed: {deleted_count}")




except Exception as error:
    logging.exception("Database backup failed")

    # Save a separate failure report
    error_file = backup_folder / "backup_errors.log"

    with open(error_file, "a", encoding="utf-8") as file:
        file.write(
            f"{datetime.now():%Y-%m-%d %H:%M:%S}"
            f" | BACKUP FAILED | {error}\n"
        )

    if backup_file.exists():
        backup_file.unlink()

    print("DATABASE BACKUP FAILED")
    print(error)
    raise


