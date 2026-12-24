"""python -m app.cli create-admin you@example.com
python -m app.cli reset-two-step"""
import sys

from sqlalchemy import delete, select

from . import activity
from .api.auth import send_password_link
from .db import system_session
from .models import Admin, LoginSession


def main(args: list[str]) -> int:
    with system_session() as s:
        admin = s.scalar(select(Admin))
        if args[:1] == ["create-admin"] and len(args) == 2:
            if admin:
                print(f"The super admin already exists: {admin.email}. Use “Forgot password” to get a new link.")
                return 1
            admin = Admin(email=args[1].strip().lower())
            s.add(admin)
            s.flush()
            if not send_password_link(s, admin, first=True):
                print("The account was made, but its email could not be queued. Check that Redis runs, then use “Forgot password” at /admin/login.")
                return 1
            print(f"Done. A password link was emailed to {admin.email}.")
            return 0
        if args == ["reset-two-step"] and admin:
            admin.totp_secret_enc, admin.totp_confirmed = None, False
            s.execute(delete(LoginSession).where(LoginSession.admin_id == admin.id))
            activity.record(s, "system", "Two-step verification reset from the server")
            s.commit()
            print("Done. Two-step verification will be set up again at the next sign-in.")
            return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
