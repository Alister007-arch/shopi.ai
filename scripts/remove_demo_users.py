#!/usr/bin/env python3
"""
CLI utility for purging historical demo and default user accounts from live databases.

Target accounts include:
- admin@trovi.store (old hardcoded default admin)
- admin@moss.internal (old demo admin)
- shopper@moss.internal (old demo shopper)
- shopper@trovi.internal (old demo customer)
- demo@trovi.store
- aditi@example.com / aditi.sharma@example.com

Security rules:
- In production (APP_ENV/ENVIRONMENT in ('production', 'prod')), the script REFUSES
  to execute without the explicit '--yes' / '-y' flag.
- In interactive/non-production mode, prompts for explicit confirmation before deleting.
- Supports '--dry-run' to inspect accounts that would be affected.
"""

import os
import sys
import argparse
from typing import List, Set

# Ensure repo root and backend directory are in sys.path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from backend.app.db.session import SessionLocal, init_db
from backend.app.db.models import User

# Canonical list of historical demo and default account emails
DEFAULT_DEMO_EMAILS = [
    "admin@trovi.store",
    "admin@moss.internal",
    "shopper@moss.internal",
    "shopper@trovi.internal",
    "demo@trovi.store",
    "aditi@example.com",
    "aditi.sharma@example.com",
]


def remove_demo_users(
    target_emails: List[str],
    dry_run: bool = False,
    is_production: bool = False,
    confirmed: bool = False,
) -> int:
    """
    Finds and deletes target demo users.
    Returns the number of users deleted (or found if dry_run=True).
    """
    clean_emails = set(e.strip().lower() for e in target_emails if e and e.strip())
    if not clean_emails:
        print("[Remove Demo Users] No target emails specified.")
        return 0

    init_db()
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.email.in_(clean_emails)).all()
        if not users:
            print("[Remove Demo Users] No matching demo or default accounts found in the active database.")
            return 0

        print(f"\n[Remove Demo Users] Found {len(users)} target demo account(s):")
        for u in users:
            print(f"  - ID: {u.id} | Email: {u.email} | Role: {u.role} | Name: {u.full_name}")

        if dry_run:
            print("\n[DRY RUN] No changes were written to the database.")
            return len(users)

        if is_production and not confirmed:
            sys.stderr.write(
                "\n[SECURITY REFUSAL] The current environment is configured as PRODUCTION.\n"
                "Refusing to delete accounts without the explicit '--yes' flag.\n"
                "Rerun with: python scripts/remove_demo_users.py --yes\n\n"
            )
            sys.exit(1)

        if not confirmed:
            try:
                ans = input("\nAre you sure you want to permanently delete these accounts? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = "n"
            if ans not in ("y", "yes"):
                print("Operation cancelled. No accounts were deleted.")
                return 0

        deleted_count = 0
        for u in users:
            email = u.email
            db.delete(u)
            deleted_count += 1
            print(f"  [DELETED] Account '{email}' removed.")

        db.commit()
        print(f"\n[SUCCESS] Successfully removed {deleted_count} demo account(s) from the database.\n")
        return deleted_count
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(
        description="Delete historical demo and default administrator/shopper accounts from live database."
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Explicitly confirm deletion (REQUIRED in production environments)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List matching accounts without deleting them."
    )
    parser.add_argument(
        "--extra-emails",
        nargs="*",
        default=[],
        help="Additional email addresses to delete."
    )
    args = parser.parse_args()

    app_env = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "development")).lower().strip()
    is_production = app_env in ("production", "prod")

    if is_production and not args.yes and not args.dry_run:
        sys.stderr.write(
            "\n[SECURITY REFUSAL] The current environment is configured as PRODUCTION.\n"
            "Refusing to delete accounts without the explicit '--yes' flag.\n"
            "Rerun with: python scripts/remove_demo_users.py --yes\n\n"
        )
        sys.exit(1)

    targets = list(DEFAULT_DEMO_EMAILS)
    if args.extra_emails:
        targets.extend(args.extra_emails)

    remove_demo_users(
        target_emails=targets,
        dry_run=args.dry_run,
        is_production=is_production,
        confirmed=args.yes,
    )


if __name__ == "__main__":
    main()
