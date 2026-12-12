"""Local owner-only operations. Never register these as agent tools."""

import argparse
import json
from pathlib import Path

from .config import validate_url
from .store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, required=True, help="Exact Hermes profile home")
    commands = parser.add_subparsers(dest="command", required=True)
    pair = commands.add_parser("pair")
    pair.add_argument("--name", required=True)
    pair.add_argument("--url", required=True)
    pair.add_argument("--device")
    commands.add_parser("devices")
    revoke = commands.add_parser("revoke")
    revoke.add_argument("device")
    args = parser.parse_args()
    if not args.home.is_dir():
        parser.error("Profile home does not exist")
    store = Store(args.home)
    if args.command == "pair":
        url = validate_url(args.url, public=True)
        code = store.issue(args.name, args.device)
        print(json.dumps({"url": url, "code": code, "expires_in": 600}))
    elif args.command == "devices":
        print(json.dumps(store.list_devices(), indent=2))
    else:
        store.revoke(args.device)
        print("Revoked")


if __name__ == "__main__":
    main()
