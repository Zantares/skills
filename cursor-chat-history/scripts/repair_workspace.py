"""Offline repair for Cursor Remote-SSH home renames. Python 3.9+, Windows."""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
from urllib.parse import urlsplit, unquote


def require(condition, message):
    if not condition:
        raise ValueError(message)


def location(folder):
    u = urlsplit(folder)
    auth = unquote(u.netloc)
    require(u.scheme == "vscode-remote" and auth.startswith("ssh-remote+")
            and not u.query and not u.fragment and u.path.startswith("/") and
            not u.path.startswith("//") and len(u.path) > 1, "Expected SSH folder URI")
    return auth, unquote(u.path)


def targets(root, old, new, fallback=None):
    require(old != new and all(re.fullmatch("[0-9a-f]{32}", x) for x in (old, new)),
            "Invalid workspace IDs")
    def folder(w):
        p = root / "User/workspaceStorage" / w / "workspace.json"
        if w == old and not p.exists() and fallback:
            return fallback
        return json.loads(p.read_text(encoding="utf-8-sig"))["folder"]
    a, b = folder(old), folder(new)
    auth, before = location(a)
    auth2, after = location(b)
    require(auth == auth2 and before != after, "Not a path change on the same SSH authority")
    return old, new, auth, before, after, b


def patch(raw, target, header=False):
    old, new, auth, before, after, folder = target
    obj = json.loads(raw)
    w = obj.get("workspaceIdentifier")
    if w is None and not header:
        return raw
    require(isinstance(w, dict) and w.get("id") in (old, new), "Unexpected workspaceIdentifier")
    uri = w.get("uri")
    require(isinstance(uri, dict) and uri.get("path") in (before, after)
            and uri.get("scheme") == "vscode-remote", "Unexpected workspace URI")
    for fields, key in ((uri, "authority"), (w, "remoteAuthority"), (obj, "remoteAuthority")):
        if key in fields:
            require(unquote(unquote(fields[key])) == auth, "Foreign authority")
            fields[key] = auth
    if "external" in uri:
        require(location(uri["external"]) in ((auth, before), (auth, after)), "Foreign external URI")
        uri["external"] = folder
    if "fsPath" in uri:
        require(uri["fsPath"].replace("\\", "/") in (before, after), "Unexpected fsPath")
        uri["fsPath"] = after.replace("/", "\\")
    uri["path"] = after
    w["id"] = new
    # Preserve original encoding, rich text, references and unknown fields verbatim.
    original = json.loads(raw)
    edits = []
    decoder = json.JSONDecoder()
    for key in ("workspaceIdentifier", "remoteAuthority"):
        if original.get(key) == obj.get(key):
            continue
        matches = list(re.finditer('"' + key + r'"\s*:\s*', raw))
        hits = [(m.end(), decoder.raw_decode(raw, m.end())) for m in matches]
        hits = [(start, end) for start, (value, end) in hits if value == original[key]]
        require(len(hits) == 1, "Ambiguous workspace field")
        start, end = hits[0]
        edits.append((start, end, json.dumps(obj[key], ensure_ascii=True, separators=(",", ":"))))
    for start, end, replacement in sorted(edits, reverse=True):
        raw = raw[:start] + replacement + raw[end:]
    require(json.loads(raw) == obj, "Unexpected JSON modification")
    return raw


def plan(db, target):
    old, new = target[:2]
    for key in ("composer.composerHeaders.tableGateEnabled", "composer.composerHeaders.migratedToTable"):
        for table in ("ItemTable", "cursorDiskKV"):
            for value, in db.execute(f"SELECT value FROM {table} WHERE key=?", (key,)):
                require(str(value).strip().strip('"').lower() in ("1", "true"), "Header gate off")
    counts = Counter()
    changes = []
    query = """SELECT composerId,workspaceId,value,isArchived,isSubagent,recency
               FROM composerHeaders WHERE workspaceId IN (?,?)"""
    for cid, wid, raw, archived, sub, _ in db.execute(query, (old, new)):
        h = json.loads(raw)
        require(h.get("composerId") == cid, "Header ID mismatch")
        if archived and not h.get("name") and "archivedAt" not in h:
            counts["deleted_skipped"] += 1
            continue
        if bool(archived) != bool(h.get("isArchived")):
            raise ValueError("Archive flag mismatch")
        updated = patch(raw, target, True)
        if updated != raw or wid != new:
            changes.append(("header", cid, updated))
            counts["headers"] += 1
        key = "composerData:" + cid
        row = db.execute("SELECT value FROM cursorDiskKV WHERE key=?", (key,)).fetchone()
        if not row or not row[0]:
            counts["no_data"] += 1
            continue
        obj = json.loads(row[0])
        require(obj.get("composerId", cid) == cid, "Body ID mismatch")
        updated = patch(row[0], target)
        if updated != row[0]:
            changes.append(("data", key, updated))
            counts["sub_data" if sub else "main_data"] += 1
    return changes, dict(counts)


def apply(db, target, changes):
    for kind, key, value in changes:
        if kind == "header":
            cur = db.execute("UPDATE composerHeaders SET workspaceId=?,value=? WHERE composerId=?",
                             (target[1], value, key))
        else:
            cur = db.execute("UPDATE cursorDiskKV SET value=? WHERE key=?", (value, key))
        require(cur.rowcount == 1, "Unexpected row count")
    require(not plan(db, target)[0], "Verification failed")
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Integrity check failed")


def unlocked(file):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(str(file), 0x80000000, 0, None, 3, 0, None)
    if handle == wintypes.HANDLE(-1).value:
        raise OSError("Database in use or inaccessible. Fully quit Cursor and try again.")
    kernel.CloseHandle(wintypes.HANDLE(handle))


def connect(file, mode):
    return sqlite3.connect(file.as_uri() + "?mode=" + mode, uri=True, timeout=3)


def run(root, target, write):
    file = root / "User/globalStorage/state.vscdb"
    with closing(connect(file, "ro")) as ro:
        changes, counts = plan(ro, target)
    print("Plan:", counts)
    if not changes or not write:
        return
    require(os.name == "nt", "Run offline on Windows")
    unlocked(file)
    require(shutil.disk_usage(Path(os.environ["LOCALAPPDATA"])).free > file.stat().st_size * 2, "Insufficient backup space")
    backup = Path(os.environ["LOCALAPPDATA"]) / "Cursor-History-Backups" / datetime.now().strftime("%Y%m%d-%H%M%S") / file.name
    backup.parent.mkdir(parents=True, exist_ok=False)
    with closing(connect(file, "rw")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        require(plan(db, target)[0] == changes, "Data changed. Run again.")
        with closing(connect(file, "ro")) as ro, closing(sqlite3.connect(backup)) as copy:
            ro.backup(copy)
            require(copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "Bad backup")
        print("Verified backup:", backup, flush=True)
        apply(db, target, changes)
    with closing(connect(file, "ro")) as ro:
        require(not plan(ro, target)[0], "Recheck failed")
    print("OK. You may reopen Cursor.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--old", required=True)
    p.add_argument("--new", required=True)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--old-folder")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    root = args.root.resolve()
    run(root, targets(root, args.old, args.new, args.old_folder), args.apply)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("STOP:", error, file=sys.stderr)
        sys.exit(1)
