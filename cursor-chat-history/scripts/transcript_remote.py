"""Remote helper. Read inventory by default. Invoked via SSH stdin."""
from pathlib import Path
import gzip
import hashlib
import json
import os
import re
import sys

root = Path.home() / ".cursor/projects"
vault = Path.home() / ".cursor/history-quarantine"
uid = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
os.umask(0o077)


def check(ok):
    if not ok:
        raise ValueError("Unexpected or changed transcript path, stopped")


def files():
    check(root.is_dir() and root.resolve() == root)
    for project in root.iterdir():
        if project.is_symlink() or ".pre-migrate" in project.name:
            continue
        folder = project / "agent-transcripts"
        if not folder.is_dir() or folder.is_symlink():
            continue
        for p in folder.iterdir():
            if p.is_symlink():
                continue
            for file in ([p / (p.name + ext) for ext in (".jsonl", ".txt")]
                         if p.is_dir() and uid.fullmatch(p.name) else [p]):
                if (file.suffix in (".jsonl", ".txt") and uid.fullmatch(file.stem)
                        and file.is_file() and not file.is_symlink()):
                    yield file


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def move(batch, entries, restore, preview=False):
    check(re.fullmatch(r"\d{8}-\d{6}", batch) and vault.resolve() == vault)
    out = vault / batch
    log = out / "manifest.json"
    if restore:
        check(out.resolve() == out and log.is_file() and not log.is_symlink())
        entries = json.loads(log.read_text())
    else:
        available = {str(p.relative_to(root)) for p in files()}
        check(entries and set(entries) <= available)
    jobs = []
    for rel, sha in entries.items():
        p = Path(rel)
        check(not p.is_absolute() and ".." not in p.parts and len(p.parts) in (3, 4)
              and p.parts[1] == "agent-transcripts" and uid.fullmatch(p.stem)
              and p.suffix in (".jsonl", ".txt"))
        src, dst = root / p, out / p
        if restore:
            src, dst = dst, src
        check(src.resolve() == src and dst.resolve() == dst)
        if restore and not src.exists() and dst.is_file() and digest(dst) == sha:
            continue
        check(src.is_file() and not dst.exists() and digest(src) == sha)
        jobs.append((src, dst, sha))
    if preview:
        return len(jobs)
    if not restore:
        out.mkdir(parents=True, exist_ok=False)
        with log.open("x") as fp:
            json.dump(entries, fp, indent=2)
            fp.flush()
            os.fsync(fp.fileno())
    done = []
    try:
        for src, dst, sha in jobs:
            dst.parent.mkdir(exist_ok=True, parents=True)
            check(src.resolve() == src and dst.resolve() == dst and digest(src) == sha)
            # A hard link fails if the destination already exists.
            os.link(src, dst)
            try:
                src.unlink()
            except Exception:
                dst.unlink()
                raise
            done.append((src, dst))
            check(digest(dst) == sha)
    except Exception:
        for src, dst in reversed(done):
            os.link(dst, src)
            dst.unlink()
        raise
    return len(done)



def rebuild(entries, apply=False):
    import tempfile
    project = entries["project"]
    check(re.fullmatch(r"[a-zA-Z0-9_.-]+", project) and not project.startswith(".")
          and ".pre-migrate" not in project)
    parent = root / project / "agent-transcripts"
    check(parent.resolve() == parent and parent.is_dir())
    known = {p.stem for p in files()}
    cid = entries["id"]
    check(uid.fullmatch(cid) and cid not in known)
    check(any(p.parent.name in entries["peers"] and p.parent.parent == parent for p in files()))
    target = parent / cid
    check(not target.exists() and not target.is_symlink())
    rows = entries["messages"]
    check({r for r, t in rows} == {"user", "assistant"})
    records = []
    for role, text in rows:
        check(isinstance(text, str) and text.strip())
        if role == "user":
            text = "<user_query>\n" + text + "\n</user_query>"
        records.append({"role": role, "message": {"content": [{"type":"text","text":text}]}})
    buf = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode()
    result = {"id":cid,"project":project,"messages":len(rows),"bytes":len(buf),
              "sha256":hashlib.sha256(buf).hexdigest(),"created":False}
    if apply:
        # Publish only the new file, never overwrite or append to an existing session.
        target.mkdir(mode=0o700)
        path = target / (cid + ".jsonl")
        with tempfile.TemporaryDirectory(dir=target) as tmp:
            staged = Path(tmp) / "text"
            staged.write_bytes(buf)
            check(digest(staged) == result["sha256"])
            os.link(staged, path)
        check(digest(path) == result["sha256"])
        result["created"] = True
    return result


def purge(batch, confirmed, apply=False):
    import time
    check(re.fullmatch(r"\d{8}-\d{6}",batch))
    folder = vault / batch
    log = folder / "manifest.json"
    check(log.resolve() == log and log.is_file())
    entries = json.loads(log.read_text())
    expired = time.time() - log.stat().st_mtime >= 30*86400
    selected = []
    for rel, sha in entries.items():
        p = Path(rel)
        check(not p.is_absolute() and ".." not in p.parts and len(p.parts) in (3,4)
              and p.parts[1]=="agent-transcripts" and uid.fullmatch(p.stem)
              and p.suffix in (".jsonl",".txt"))
        file = folder / p
        check(file.resolve()==file)
        if file.is_file() and p.stem in confirmed and not (root / p).exists():
            check(digest(file)==sha)
            selected.append((file,sha))
    if apply:
        check(expired)
        for file,sha in selected:
            check(digest(file)==sha)
            file.unlink()
    return {"eligible_age":expired,"verified":len(selected),"removed":len(selected) if apply else 0}


def usage():
    def size(folder):
        return sum(p.stat().st_size for p in folder.rglob("*")
                   if p.is_file() and not p.is_symlink() and p.resolve()==p) if folder.is_dir() else 0
    return {"transcript_bytes":sum(p.stat().st_size for p in files()),"quarantine_bytes":size(vault)}

def run(action="scan", batch="", entries=None):
    if action in ("preview-rebuild","rebuild"):
        print(json.dumps(rebuild(entries,action=="rebuild")))
        return
    if action in ("preview-purge","purge"):
        print(json.dumps(purge(batch,entries,action=="purge")))
        return
    if action=="usage":
        print(json.dumps(usage()))
        return
    if action=="preview-restore":
        print(json.dumps({"restorable":move(batch,entries,True,True)}))
        return
    if action in ("quarantine", "restore"):
        print(json.dumps({"moved": move(batch, entries, action == "restore")}))
        return
    result = {}
    for p in files():
        rel = str(p.relative_to(root))
        if action == "read":
            if rel not in entries:
                continue
            check(digest(p) == entries[rel])
            texts = []
            if p.suffix == ".jsonl":
                for line in p.open(encoding="utf-8", errors="replace"):
                    if not line.strip():
                        continue
                    item = json.loads(line)
                    role = item.get("role")
                    if role not in ("user", "assistant"):
                        continue
                    c = item.get("message", {}).get("content", [])
                    text = c if isinstance(c, str) else "\n".join(
                        x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
                    if text.strip():
                        texts.append((role, text))
            else:
                # Legacy text files have no reliable role boundaries.
                texts = [("transcript",p.read_text(encoding="utf8",errors="replace"))]
            result[rel] = texts
        else:
            result[rel] = [digest(p), int(p.stat().st_mtime * 1000)]
    sys.stdout.buffer.write(gzip.compress(json.dumps(result, ensure_ascii=False).encode(), 2))
