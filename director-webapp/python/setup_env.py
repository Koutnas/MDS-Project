import secrets
import sys
import getpass
from pathlib import Path
from argon2 import PasswordHasher

ENV = Path(__file__).resolve().parent / ".env"
ph = PasswordHasher()


def ask_director_password():
    pw = getpass.getpass("Director password (leave empty to generate one): ")
    if not pw:
        pw = secrets.token_urlsafe(12)
        print(f"  Generated director password: {pw}")
    elif pw != getpass.getpass("Repeat: "):
        sys.exit("Passwords don't match.")
    return f"DIRECTOR_PASSWORD_HASH='{ph.hash(pw)}'"


if "--director" in sys.argv:          # change only the director password
    if not ENV.exists():
        sys.exit("No .env yet, run without --director first.")
    lines = [l for l in ENV.read_text(encoding="utf-8").splitlines()
             if not l.startswith("DIRECTOR_PASSWORD_HASH=")]
    lines.append(ask_director_password())
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Director password updated. Restart the app.")
    sys.exit()

if ENV.exists():
    sys.exit(f"{ENV} already exists. Use --director to change the login password, or delete it to regenerate everything.")

obs_pw = secrets.token_urlsafe(16)
ENV.write_text(
    f"FLASK_SECRET_KEY={secrets.token_hex(32)}\n"
    f"OBS_WS_PASSWORD={obs_pw}\n"
    f"{ask_director_password()}\n",
    encoding="utf-8",
)
print(f"Created {ENV}")
print(f"  OBS WebSocket password: {obs_pw}")
print("Paste it into OBS -> Tools -> WebSocket Server Settings.")