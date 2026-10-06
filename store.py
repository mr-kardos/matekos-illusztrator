"""Where figures are kept.

Every figure is a folder (task, run log, spec, PNG/SVG, versions). The page always works on a
local copy under results/web/. With Supabase configured (SUPABASE_URL, SUPABASE_SERVICE_KEY),
every finished run is also uploaded, so the history and the library survive restarts of the
hosted app; folders are downloaded again when someone opens them.

Supabase holds:
  - a table "figures": one row per figure (folder, user, category, title, ok, cost, file list),
    for the history, the library and the credit counter without downloading anything;
  - a private storage bucket "figures": the folder's files under <folder>/<path>.
Only the server talks to Supabase, with the service key; nothing is public.
"""
import datetime
import json
import os
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results", "web")
NAME = "abra"

MIME = {".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json", ".txt": "text/plain; charset=utf-8"}


class StoreUnavailable(Exception):
    """The remote store cannot be reached (e.g. a paused free Supabase project)."""


def _read(folder, fname, as_json=False):
    path = os.path.join(RESULTS, folder, fname)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f) if as_json else f.read()


def uploaded(rel):
    """Which files are kept in the shared store: everything except the failed attempts' images (about
    nine tenths of a new figure's size; only their text, the model's answers and the checks, is kept)."""
    return not (rel.startswith("attempts/") and rel.lower().endswith((".png", ".svg")))


def folder_row(folder):
    """The index row of a local folder: who, what, whether a figure exists, what it cost."""
    task = " ".join((_read(folder, "task.txt") or "").split())
    run = _read(folder, f"{NAME}.run.json", as_json=True) or {}
    edits = _read(folder, "edits.json", as_json=True) or []
    cost = float(run.get("cost_usd", 0) or 0)
    for fn in os.listdir(os.path.join(RESULTS, folder)):          # every modification, also failed ones
        if fn.startswith("edit") and fn.endswith(".run.json"):
            try:
                with open(os.path.join(RESULTS, folder, fn), encoding="utf-8") as f:
                    cost += float(json.load(f).get("cost_usd", 0) or 0)
            except (OSError, ValueError):
                pass
    files = []
    root = os.path.join(RESULTS, folder)
    size = 0
    for base, _, names in os.walk(root):
        for n in names:
            rel = os.path.relpath(os.path.join(base, n), root).replace(os.sep, "/")
            if not uploaded(rel):
                continue
            files.append(rel)
            size += os.path.getsize(os.path.join(base, n))
    try:
        created = datetime.datetime.strptime(folder[:15], "%Y%m%d-%H%M%S").isoformat()
    except ValueError:
        created = datetime.datetime.now().isoformat(timespec="seconds")
    score = _read(folder, "score.json", as_json=True)
    bench = _read(folder, "bench.json", as_json=True) or {}
    return {"folder": folder, "user_name": (_read(folder, "user.txt") or "helyi").strip(),
            "score": score, "score_total": (score or {}).get("total"),
            "bench_run": bench.get("run"), "bench_task": bench.get("task"),
            "mode": (_read(folder, "mode.txt") or "geometry").strip(), "title": task[:200],
            "ok": os.path.exists(os.path.join(root, f"{NAME}.png")), "cost_usd": round(cost, 5),
            "versions": len(edits) + 1, "demo": os.path.exists(os.path.join(root, "demo.txt")),
            "files": sorted(files), "bytes": size, "created_at": created}


# ---------------------------------------------------------------- local files only
class LocalStore:
    remote = False

    def list(self, user=None, limit=500):
        if not os.path.isdir(RESULTS):
            return []
        rows = [folder_row(d) for d in sorted(os.listdir(RESULTS), reverse=True)
                if os.path.isdir(os.path.join(RESULTS, d))]
        if user is not None:
            rows = [r for r in rows if r["user_name"] == user]
        return rows[:limit]

    def ensure_local(self, folder):
        return os.path.isdir(os.path.join(RESULTS, folder))

    def fetch(self, folder, relpath, fresh=False):
        return os.path.exists(os.path.join(RESULTS, folder, relpath))

    def save(self, folder):
        pass

    def delete(self, folder):
        delete_figure(self, folder)


# ---------------------------------------------------------------- Supabase
class SupabaseStore:
    remote = True

    def __init__(self, url, key, bucket="figures", table="figures", timeout=20):
        self.url, self.key, self.bucket, self.table, self.timeout = url.rstrip("/"), key, bucket, table, timeout

    def _req(self, method, path, body=None, headers=None, raw=False):
        # new Supabase keys (sb_secret_...) go in the apikey header only; the legacy service_role key (a JWT)
        # is also sent as the bearer token
        h = {"apikey": self.key}
        if not self.key.startswith("sb_"):
            h["Authorization"] = f"Bearer {self.key}"
        h.update(headers or {})
        data = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
        if body is not None and not isinstance(body, bytes):
            h.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                payload = r.read()
        except urllib.error.HTTPError as e:
            raise StoreUnavailable(f"Supabase answered {e.code}: {e.read()[:200]!r}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise StoreUnavailable(f"Supabase cannot be reached: {e}") from None
        if raw:
            return payload
        return json.loads(payload) if payload else None

    # the index
    BASE_COLS = "folder,user_name,mode,title,ok,cost_usd,versions,demo,created_at"
    NEW_COLS = ",score,score_total,bench_run,bench_task,bytes"   # scores, benchmark runs, sizes (added later)
    old_table = False                                         # created before the new columns existed

    def list(self, user=None, limit=500):
        q = {"select": self.BASE_COLS + self.NEW_COLS, "order": "folder.desc", "limit": str(limit)}
        if user is not None:
            q["user_name"] = f"eq.{user}"
        try:
            rows = self._req("GET", f"/rest/v1/{self.table}?{urllib.parse.urlencode(q)}") or []
            self.old_table = False
            return rows
        except StoreUnavailable as e:
            if "column" not in str(e).lower():
                raise
            self.old_table = True                             # run supabase_setup.sql again to add them
            q["select"] = self.BASE_COLS
            return self._req("GET", f"/rest/v1/{self.table}?{urllib.parse.urlencode(q)}") or []

    def _files(self, folder):
        q = {"select": "files", "folder": f"eq.{folder}"}
        rows = self._req("GET", f"/rest/v1/{self.table}?{urllib.parse.urlencode(q)}") or []
        return rows[0]["files"] if rows else []

    # the files
    def fetch(self, folder, relpath, fresh=False):
        """One file into the local copy (e.g. a thumbnail for the library). fresh: download it even if a
        local copy exists (that copy may belong to a different figure of the same name)."""
        local = os.path.join(RESULTS, folder, relpath)
        if os.path.exists(local) and not fresh:
            return True
        data = self._req("GET", f"/storage/v1/object/{self.bucket}/{urllib.parse.quote(folder + '/' + relpath)}",
                         raw=True)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, "wb") as f:
            f.write(data)
        return True

    def ensure_local(self, folder):
        """The whole folder into the local copy, if it is not there yet."""
        files = self._files(folder)
        for rel in files:
            self.fetch(folder, rel)
        return bool(files)

    def delete(self, folder):
        delete_figure(self, folder)

    def save(self, folder):
        """Upload the folder's files and update its index row. A figure keeps the owner its index row
        already has (it may have been reassigned there), so modifying it later does not move it back."""
        row = folder_row(folder)
        q = {"select": "user_name", "folder": f"eq.{folder}"}
        existing = self._req("GET", f"/rest/v1/{self.table}?{urllib.parse.urlencode(q)}") or []
        if existing and existing[0].get("user_name"):
            row["user_name"] = existing[0]["user_name"]
        root = os.path.join(RESULTS, folder)
        for rel in row["files"]:
            with open(os.path.join(root, rel), "rb") as f:
                data = f.read()
            ext = os.path.splitext(rel)[1].lower()
            self._req("POST", f"/storage/v1/object/{self.bucket}/{urllib.parse.quote(folder + '/' + rel)}", data,
                      headers={"Content-Type": MIME.get(ext, "application/octet-stream"), "x-upsert": "true"})
        try:                                                  # always the full row first: columns may have been added
            self._req("POST", f"/rest/v1/{self.table}?on_conflict=folder", row,
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
            self.old_table = False
        except StoreUnavailable as e:
            if "column" not in str(e).lower():
                raise
            self.old_table = True                             # the files (with score.json) are saved anyway
            short = {k: v for k, v in row.items() if k not in ("score", "score_total", "bench_run", "bench_task", "bytes")}
            self._req("POST", f"/rest/v1/{self.table}?on_conflict=folder", short,
                      headers={"Prefer": "resolution=merge-duplicates,return=minimal"})


def _list_objects(st_, prefix):
    """Every stored object under a folder, with its size (the storage API lists one level at a time)."""
    out = []
    items = st_._req("POST", f"/storage/v1/object/list/{st_.bucket}",
                     {"prefix": prefix, "limit": 1000, "offset": 0}) or []
    for it in items:
        name = it.get("name")
        if not name:
            continue
        if it.get("id") is None:                       # a sub-folder (attempts/, versions/v1/...)
            out += _list_objects(st_, f"{prefix}{name}/")
        else:
            out.append((f"{prefix}{name}", int((it.get("metadata") or {}).get("size") or 0)))
    return out


def delete_objects(st_, paths):
    for i in range(0, len(paths), 100):
        st_._req("DELETE", f"/storage/v1/object/{st_.bucket}", {"prefixes": paths[i:i + 100]})


def delete_figure(st_, folder):
    """A figure's files and its index row; the local copy too."""
    import shutil
    if getattr(st_, "remote", False):
        paths = [p for p, _ in _list_objects(st_, folder + "/")]
        if paths:
            delete_objects(st_, paths)
        st_._req("DELETE", f"/rest/v1/{st_.table}?folder=eq.{urllib.parse.quote(folder)}")
    shutil.rmtree(os.path.join(RESULTS, folder), ignore_errors=True)


def measure_and_slim(st_, folder):
    """A figure saved before sizes were recorded: remove its failed attempts' images from the store and
    record its real size. Returns the size in bytes."""
    objs = _list_objects(st_, folder + "/")
    drop = [p for p, _ in objs if not uploaded(p[len(folder) + 1:])]
    if drop:
        delete_objects(st_, drop)
    keep = [(p, n) for p, n in objs if p not in set(drop)]
    size = sum(n for _, n in keep)
    st_._req("PATCH", f"/rest/v1/{st_.table}?folder=eq.{urllib.parse.quote(folder)}",
             {"bytes": size, "files": sorted(p[len(folder) + 1:] for p, _ in keep)}, headers={"Prefer": "return=minimal"})
    return size


def usage(rows):
    return sum(int(r.get("bytes") or 0) for r in rows)


def cleanup(st_, rows, quota, at=0.9, to=0.8, keep=()):
    """The storage guard: above `at` of the quota, the oldest conversations are deleted until usage is
    below `to`. Benchmark figures and the folders in `keep` are never deleted. Returns the deleted folders."""
    used = usage(rows)
    if used <= at * quota:
        return []
    gone = []
    for r in sorted(rows, key=lambda r: (str(r.get("created_at", "")), r["folder"])):
        if used <= to * quota:
            break
        if r.get("bench_run") or r["folder"] in keep:
            continue
        delete_figure(st_, r["folder"])
        used -= int(r.get("bytes") or 0)
        gone.append(r["folder"])
    return gone


def _repair_fields(fetch_json):
    bench, score = fetch_json("bench.json") or {}, fetch_json("score.json")
    fields = {}
    if bench.get("run"):
        fields.update(bench_run=bench["run"], bench_task=bench.get("task"))
    if score:
        fields.update(score=score, score_total=score.get("total"))
    return fields


def repair_rows(st_, rows):
    """Benchmark figures saved before the score / benchmark columns existed have them only in their files
    (bench.json, score.json). Fill in their index rows from those files. Returns how many were repaired."""
    if not getattr(st_, "remote", False):
        return 0
    fixed = 0
    for r in rows:
        folder = r.get("folder", "")
        if not folder.startswith("bench-") or (r.get("bench_run") and r.get("score") is not None):
            continue
        files = set(st_._files(folder))

        def fetch_json(name, folder=folder, files=files):
            if name not in files:
                return None
            raw = st_._req("GET", f"/storage/v1/object/{st_.bucket}/{urllib.parse.quote(folder + '/' + name)}", raw=True)
            try:
                return json.loads(raw.decode("utf-8-sig"))
            except ValueError:
                return None
        fields = _repair_fields(fetch_json)
        if fields and (fields.get("bench_run") != r.get("bench_run") or ("score" in fields and r.get("score") is None)):
            st_._req("PATCH", f"/rest/v1/{st_.table}?folder=eq.{urllib.parse.quote(folder)}", fields,
                     headers={"Prefer": "return=minimal"})
            fixed += 1
    return fixed


def get_store(setting):
    """Supabase if configured, otherwise local files. setting(key) reads secrets or the environment."""
    url, key = setting("SUPABASE_URL"), setting("SUPABASE_SERVICE_KEY")
    return SupabaseStore(url, key) if url and key else LocalStore()


# ---------------------------------------------------------------- spending from the index
def spent(rows, since=None, user=None):
    """Cost of the listed figures (demo runs excluded), optionally since a date and for one user."""
    total = 0.0
    for r in rows:
        if r.get("demo"):
            continue
        if user is not None and r.get("user_name") != user:
            continue
        if since is not None and str(r.get("created_at", ""))[:10] < str(since):
            continue
        total += float(r.get("cost_usd", 0) or 0)
    return total


def figures_today(rows, user):
    today = datetime.date.today().isoformat()
    return sum(1 for r in rows if r.get("user_name") == user and str(r.get("created_at", ""))[:10] == today
               and not r.get("demo"))
