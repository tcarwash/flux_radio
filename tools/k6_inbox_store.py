"""Read-only namespace preflight for an offline 512 KiB KUL2 backup.

No serial access, formatting, restore, or automatic writes. Report ownership
without exposing message text; decoding messages separately requires consent.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from k6_user_object_ids import INBOX_OBJECT_ID
from k6_user_store_migrate import locations
from k6_inbox_snapshot import decode, MAX_SIZE


def inspect(raw: bytes) -> dict:
    directory = locations(raw)
    extent = directory.get(INBOX_OBJECT_ID)
    if extent is None:
        return dict(id=INBOX_OBJECT_ID, state="absent", bytes=0)
    offset, length = extent
    state = "collision"
    if 16 <= length <= MAX_SIZE:
        try:
            # Validation only: do not return the parsed private text.
            decode(bytes(raw[offset:offset+length]), consent=True)
            state = "valid_fin1"
        except ValueError:
            pass
    return dict(id=INBOX_OBJECT_ID, state=state, bytes=length)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("backup", type=Path)
    args = p.parse_args()
    try:
        status = inspect(args.backup.read_bytes())
    except (ValueError, OSError) as exc:
        print(json.dumps(dict(state="unreadable", error=str(exc))))
        return 2
    print(json.dumps(status))
    return 2 if status["state"] == "collision" else 0


if __name__ == "__main__":
    raise SystemExit(main())
