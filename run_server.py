"""
Start the Pur En Lonyo system with the Waitress web server.

    python run_server.py

Open http://127.0.0.1:8000 in a browser. To let other computers on the
office network use it, set HOST=0.0.0.0 in the .env file.
"""
import os
import socket

from waitress import serve

from app import app

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

if __name__ == "__main__":
    print()
    print("  Pur En Lonyo Cooperative System is running")
    print(f"  Website:      http://127.0.0.1:{PORT}/")
    print(f"  Staff login:  http://127.0.0.1:{PORT}/login")
    if HOST == "0.0.0.0":
        try:
            ip = socket.gethostbyname(socket.gethostname())
            print(f"  Other office computers: http://{ip}:{PORT}/")
        except OSError:
            pass
    print("  Keep this window open. Close it (or press Ctrl+C) to stop the system.")
    print()
    serve(app, host=HOST, port=PORT, threads=8)
