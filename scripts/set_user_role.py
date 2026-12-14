"""Make an existing account an administrator, or turn it back into a regular user.

Usage (from the project folder, with .env pointing at the database):
    python scripts/set_user_role.py admin@example.com admin
    python scripts/set_user_role.py admin@example.com user
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from activity_log import MODULE_ADMIN, ROLES, log_activity  # noqa: E402
from database import get_connection, init_schema  # noqa: E402


def main(argv):
    if len(argv) != 3 or argv[2] not in ROLES:
        print(__doc__)
        return 2
    email, role = argv[1].lower().strip(), argv[2]
    init_schema()  # adds the role column and activity log to an older database
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET role = %s WHERE email = %s", (role, email))
        updated = cursor.rowcount
        cursor.execute("SELECT id, full_name, email FROM users WHERE email = %s", (email,))
        row = cursor.fetchone()
        cursor.close()
    if not updated or row is None:
        print(f"No account found for {email}. Sign in once first so the account exists.")
        return 1
    log_activity({"id": row[0], "full_name": row[1], "email": row[2], "role": role},
                 "change_role", MODULE_ADMIN, f"Role set to {role} from the server console.")
    print(f"{email} is now {role}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
