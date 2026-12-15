import argparse
import getpass
import sqlite3
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.main import create_local_user


def main():
    parser = argparse.ArgumentParser(description="Manage local accessibility-panel accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="Create a local account")
    create.add_argument("username")
    create.add_argument("--role", choices=("admin", "reviewer", "viewer"), required=True)
    args = parser.parse_args()

    password = getpass.getpass("New password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords do not match.")
    try:
        user_id = create_local_user(args.username, password, args.role)
    except (ValueError, sqlite3.IntegrityError) as error:
        parser.error(str(error))
    print(f"Created {args.role} account '{args.username.strip().lower()}' (id {user_id}).")


if __name__ == "__main__":
    main()
