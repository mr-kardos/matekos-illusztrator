"""Upload the figures made on this computer (results/web/) to the shared Supabase store.

    python tools/upload_local.py            upload every local figure (benchmark runs, scores included)
    python tools/upload_local.py --dry-run  only list what would be uploaded

Reads SUPABASE_URL and SUPABASE_SERVICE_KEY from .streamlit/secrets.toml (or the environment).
Figures already in Supabase are updated, not duplicated. Afterwards the online app shows them in
the library, and benchmark runs with their scores on the Benchmark page.
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import store  # noqa: E402


def setting(key):
    if os.environ.get(key):
        return os.environ[key]
    path = os.path.join(ROOT, ".streamlit", "secrets.toml")
    if os.path.exists(path):
        import tomllib
        with open(path, "rb") as f:
            return tomllib.load(f).get(key)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    url, key = setting("SUPABASE_URL"), setting("SUPABASE_SERVICE_KEY")
    if not (url and key):
        sys.exit("SUPABASE_URL and SUPABASE_SERVICE_KEY are missing: put them into .streamlit/secrets.toml")
    local = store.LocalStore().list(limit=100000)
    if not local:
        sys.exit("No local figures in results/web/.")
    remote = store.SupabaseStore(url, key)
    runs = sorted({r["bench_run"] for r in local if r.get("bench_run")})
    print(f"{len(local)} local figures; benchmark runs: {', '.join(runs) or 'none'}")
    if args.dry_run:
        return
    done = 0
    for i, r in enumerate(local, 1):
        try:
            remote.save(r["folder"])
            done += 1
            print(f"  {i}/{len(local)}  {r['folder']}")
        except store.StoreUnavailable as e:
            print(f"  {i}/{len(local)}  {r['folder']}: FAILED ({e})")
    print(f"{done} of {len(local)} figures uploaded.")
    if remote.old_table:
        print("Note: the Supabase table has no score / benchmark columns yet. Run supabase_setup.sql again in the "
              "SQL Editor, then run this tool once more, so the Benchmark page can show the runs.")


if __name__ == "__main__":
    main()
