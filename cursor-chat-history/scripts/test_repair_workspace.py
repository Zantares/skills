"""Regression checks using synthetic data or a read-only, in-memory subset."""
import sqlite3
import sys
import json
from pathlib import Path
from contextlib import closing
import repair_workspace as repair


def fixture():
    mem = sqlite3.connect(":memory:")
    mem.executescript("""
        CREATE TABLE composerHeaders(composerId TEXT PRIMARY KEY, workspaceId TEXT,
            value TEXT, isArchived INT, isSubagent INT, recency INT);
        CREATE TABLE cursorDiskKV(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE ItemTable(key TEXT PRIMARY KEY, value TEXT);
    """)
    return mem


def test(db, target):
    old, new = target[:2]
    before = db.serialize()
    with db:
        edits, stats = repair.plan(db, target)
        print("In-memory plan:", stats)
        repair.apply(db, target, edits)
        assert not repair.plan(db, target)[0]
        for cid, raw, archived in db.execute("SELECT composerId,value,isArchived FROM composerHeaders"):
            h = json.loads(raw)
            if archived and not h.get("name") and "archivedAt" not in h:
                continue
            assert h["workspaceIdentifier"]["id"] == new
    check = sqlite3.connect(":memory:")
    check.deserialize(before)
    for table, k in (("cursorDiskKV", "key"), ("composerHeaders", "composerId")):
        for key, raw in check.execute(f"SELECT {k},value FROM {table}"):
            newraw = db.execute(f"SELECT value FROM {table} WHERE {k}=?", (key,)).fetchone()[0]
            if raw == newraw:
                continue
            a, b = json.loads(raw), json.loads(newraw)
            for field in ("workspaceIdentifier", "remoteAuthority"):
                a.pop(field, None)
                b.pop(field, None)
            assert a == b
    print("OK: unchanged content outside workspace fields; idempotent")


def synthetic():
    old, new = "a"*32, "b"*32
    target = old, new, "ssh-remote+demo", "/old", "/new", "vscode-remote://ssh-remote%2Bdemo/new"
    db = fixture()
    for cid in ["active", "deleted", "archived"]:
        h = dict(composerId=cid, workspaceIdentifier=dict(id=old, uri=dict(
            scheme="vscode-remote", path="/old", authority="ssh-remote+demo")),
            text="keep /old and /old2", isArchived=cid!="active")
        if cid == "archived":
            h["archivedAt"] = 123
        raw = json.dumps(h)
        db.execute("INSERT INTO composerHeaders VALUES (?,?,?,?,0,1)", (cid,old,raw,cid!="active"))
        db.execute("INSERT INTO cursorDiskKV VALUES (?,?)", ("composerData:"+cid,raw))
    db.execute("INSERT INTO cursorDiskKV VALUES ('bubbleId:example','unchanged')")
    db.commit()
    test(db,target)
    assert db.execute("SELECT composerId FROM composerHeaders WHERE workspaceId=?", (old,)).fetchall()==[("deleted",)]
    db.execute("UPDATE cursorDiskKV SET value=replace(value,'ssh-remote+demo','ssh-remote+other') WHERE key='composerData:active'")
    try:
        repair.plan(db,target)
    except ValueError:
        print("OK: rejected foreign authority")
    else:
        raise AssertionError("Expected cross-host rejection")



def offline():
    import tempfile
    import os
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LOCALAPPDATA=tmp):
        root = Path(tmp)
        old, new = "a"*32, "b"*32
        for wid, name in [(old,"old"),(new,"new")]:
            p = root/"User/workspaceStorage"/wid/"workspace.json"
            p.parent.mkdir(parents=True)
            p.write_text(json.dumps({"folder":"vscode-remote://ssh-remote%2Bdemo/"+name}))
        target = repair.targets(root,old,new)
        file = root/"User/globalStorage/state.vscdb"
        file.parent.mkdir(parents=True)
        mem = fixture()
        header = {"composerId":"chat","workspaceIdentifier":{"id":old,"uri":{
            "scheme":"vscode-remote","authority":"ssh-remote+demo","path":"/old"}}}
        raw = json.dumps(header)
        mem.execute("INSERT INTO composerHeaders VALUES ('chat',?,?,0,0,1)",(new,raw))
        mem.execute("INSERT INTO cursorDiskKV VALUES ('composerData:chat',?)",(raw,))
        mem.commit()
        with closing(sqlite3.connect(file)) as disk:
            mem.backup(disk)
            disk.execute("PRAGMA journal_mode=WAL")
        repair.run(root,target,True)
        repair.run(root,target,True)
        backups = list((root/"Cursor-History-Backups").glob("*/state.vscdb"))
        assert len(backups)==1
        with closing(repair.connect(backups[0],"ro")) as saved:
            assert len(repair.plan(saved,target)[0]) == 2
        print("OK: offline backup, WAL transaction, repeated run and original backup contents")

if __name__ == "__main__":
    if sys.platform == "win32":
        offline()
    synthetic()
    if len(sys.argv)>1:
        root, old, new = sys.argv[1:]
        root = Path(root)
        db = fixture()
        with closing(repair.connect(root/"User/globalStorage/state.vscdb","ro")) as ro:
            for row in ro.execute("SELECT composerId,workspaceId,value,isArchived,isSubagent,recency FROM composerHeaders WHERE workspaceId IN (?,?)",(old,new)):
                db.execute("INSERT INTO composerHeaders VALUES (?,?,?,?,?,?)",row)
                body = ro.execute("SELECT key,value FROM cursorDiskKV WHERE key=?",("composerData:"+row[0],)).fetchone()
                if body:
                    db.execute("INSERT INTO cursorDiskKV VALUES (?,?)",body)
        db.commit()
        test(db,repair.targets(root,old,new))
