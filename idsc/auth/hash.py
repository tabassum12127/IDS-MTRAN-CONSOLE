"""Print a ready-to-paste admin entry for .streamlit/secrets.toml.

python -m idsc.auth.hash --username admin

The password is read twice without echo and never printed or stored.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from idsc.auth.passwords import MIN_LENGTH, hash_password

USERNAME = re.compile(r"^[a-z][a-z0-9_-]{2,31}$")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--username", required=True, help="lower case, 3 to 32 characters")
    args = ap.parse_args(argv)
    if not USERNAME.fullmatch(args.username):
        print("Username: lower case letters, digits, _ or -, 3 to 32 characters.", file=sys.stderr)
        return 2
    first = getpass.getpass(f"New password (at least {MIN_LENGTH} characters): ")
    if getpass.getpass("Same password again: ") != first:
        print("The two passwords differ. Nothing was printed.", file=sys.stderr)
        return 1
    try:
        entry = hash_password(first)
    except ValueError as e:
        print(str(e), file=sys.stderr)
        return 1
    print("\nPaste these two lines into .streamlit/secrets.toml (or the hosted Secrets box):\n")
    print("[admins]")
    print(f'{args.username} = "{entry}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
