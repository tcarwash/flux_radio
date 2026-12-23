"""Read-only UV-21 archived NOR partition review. Never opens serial."""
import argparse, hashlib, json, zlib
from k6_user_store_migrate import objects
from pathlib import Path
NOR_BYTES=0x200000
BASE=0x160000
END=0x1e0000
SECTOR=4096

def inspect(raw):
    if len(raw)!=NOR_BYTES:
        raise ValueError("expected complete 2 MiB physical NOR snapshot")
    occupied=[a for a in range(BASE,END,SECTOR)
              if raw[a:a+SECTOR]!=b'\xff'*SECTOR]
    return dict(target='uv21-v006',snapshot_sha256=hashlib.sha256(raw).hexdigest(),
                candidate_base=BASE,candidate_end=END,bytes=END-BASE,
                occupied_sectors=occupied,archived_region_erased=not occupied,
                physical_write_allowed=False,live_validated=False,
                object_ids=255,allocatable_sectors=126)

def review_additions(snapshot, candidate_bank):
    """Compare full archived NOR with an offline candidate; no write sequence.

    A recognized KUL2 directory is required unless the entire partition is
    erased. Unknown occupied bytes are never treated as a blank library.
    The result is NOT authorization to program the candidate image.
    """
    report=inspect(snapshot)
    if len(candidate_bank)!=END-BASE:
        raise ValueError("expected exact candidate bank size")
    old=snapshot[BASE:END]
    before={} if report["archived_region_erased"] else objects(old)
    after=objects(candidate_bank)
    if any(after.get(i)!=b for i,b in before.items()):
        raise ValueError("candidate removes or replaces an existing object")
    additions=sorted(set(after)-set(before))
    if not additions:
        raise ValueError("candidate has no new objects")
    # Hash and CRC bind the review to the exact archive, not live hardware.
    report.update(candidate_sha256=hashlib.sha256(candidate_bank).hexdigest(),
        preserved_ids=sorted(before),added_ids=additions,
        sector_evidence=[{"addr":BASE+off,
            "before_crc32":f"{zlib.crc32(old[off:off+SECTOR]):08x}",
            "before_used":sum(x!=255 for x in old[off:off+SECTOR]),
            "candidate_crc32":f"{zlib.crc32(candidate_bank[off:off+SECTOR]):08x}",
            "changed":old[off:off+SECTOR]!=candidate_bank[off:off+SECTOR]}
            for off in range(0,END-BASE,SECTOR)],
        outside_sha256=hashlib.sha256(snapshot[:BASE]+snapshot[END:]).hexdigest(),
        requires_fresh_live_readback=True, transaction_verified=False,
        physical_write_allowed=False)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot',type=Path)
    args=p.parse_args()
    report=inspect(args.snapshot.read_bytes())
    print(json.dumps(report,indent=2))
    return 0 if report['archived_region_erased'] else 1

if __name__=='__main__':
    raise SystemExit(main())
