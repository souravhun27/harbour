import argparse

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.services.auth import BootstrapConfigurationError, bootstrap_platform_admin


def main() -> int:
    parser = argparse.ArgumentParser(prog="harbour")
    parser.add_argument(
        "command",
        choices=["bootstrap-admin"],
        help="Provision the platform administrator from ADMIN_EMAIL and ADMIN_PASSWORD",
    )
    args = parser.parse_args()
    if args.command == "bootstrap-admin":
        try:
            with SessionLocal() as database:
                user, created = bootstrap_platform_admin(database)
        except BootstrapConfigurationError as exc:
            parser.error(str(exc))
        print(
            f"Platform administrator {'created' if created else 'verified'} "
            f"for {user.email}."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
