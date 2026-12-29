"""Read-only by default. Sync Cursor rules or one explicitly selected skill."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

from codex_links import indirect


def validate(path):
    for part in (path, *path.parents):
        if indirect(part):
            raise ValueError(f"indirect path: {part}")


def read(path):
    validate(path)
    return path.read_bytes() if path.exists() else None


def decision(local, repo, base):
    if local == repo:
        return "same"
    if base is None:
        return "pull" if local is None else "collect" if repo is None else "BLOCK"
    if local is not None and repo is not None:
        if local == base:
            return "pull"
        if repo == base:
            return "collect"
    return "BLOCK"


def write(path, old, new):
    if new == old:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "new"
        staged.write_bytes(new)
        if read(path) != old:
            raise ValueError(f"changed during sync: {path}")
        staged.replace(path)


def rules(cursor, action):
    roots = [cursor / "rules", cursor / "skills-repo/rules", cursor / ".skill-sync-state/rules"]
    names = set()
    for root in roots:
        validate(root)
        names.update(p.name for p in root.glob("*.mdc"))
    if not roots[1].is_dir():
        raise ValueError("missing repository rules")
    ok = True
    for name in sorted(names):
        local, repo, base = [root / name for root in roots]
        a, b, c = map(read, (local, repo, base))
        status = decision(a, b, c)
        print(status, name)
        if status == "BLOCK":
            ok = False
        elif action != "check":
            if status == "pull" and action == "pull":
                write(local, a, b)
                a = b
            elif status == "collect" and action == "collect":
                write(repo, b, a)
                b = a
            if a == b and a is not None and read(local) == read(repo) == a:
                write(base, c, a)
    return ok


def inventory(folder):
    validate(folder)
    if not folder.exists():
        return {}
    if not folder.is_dir():
        raise ValueError(f"not a directory: {folder}")
    files = {}
    def fail(exc):
        raise exc
    for top, dirs, names in os.walk(folder, onerror=fail):
        for name in dirs + names:
            p = Path(top) / name
            if indirect(p) or name.lower() in {".git", ".env"}:
                raise ValueError(f"unsafe entry: {p}")
            if name in names:
                if not p.is_file():
                    raise ValueError(f"not a regular file: {p}")
                files[p.relative_to(folder)] = p.read_bytes()
    return files


def mirror(cursor, store, name, direction, apply):
    repo = cursor / "skills-repo"
    if not name or name.startswith(".") or any(c in name for c in "/\\:") or name.lower() in {"codex", "rules"}:
        raise ValueError("expected one skill name")
    validate(store)
    validate(repo)
    if not store.is_absolute() or not store.is_dir() or (store / ".git").exists():
        raise ValueError("expected an absolute live store path")
    for protected in (repo, cursor / "skills-cursor", cursor.parent / ".agents/skills"):
        if store == protected or store in protected.parents or protected in store.parents:
            raise ValueError("overlapping or protected store")
    src, dst = store / name, repo / name
    if direction == "restore":
        src, dst = dst, src
    a, b = inventory(src), inventory(dst)
    if not a.get(Path("SKILL.md")) or (dst.exists() and not b.get(Path("SKILL.md"))):
        raise ValueError("missing SKILL.md or conflicting destination")
    for file in sorted(a.keys() | b.keys()):
        if a.get(file) != b.get(file):
            print("DELETE" if file not in a else "WRITE", file)
    if a == b or not apply:
        return a == b
    if inventory(dst) != b or inventory(src) != a:
        raise ValueError("changed during sync")
    for file in sorted(a):
        write(dst / file, b.get(file), a[file])
        shutil.copymode(src / file, dst / file)
    for file in sorted(b.keys() - a.keys()):
        if read(dst / file) != b[file]:
            raise ValueError(f"changed during sync: {file}")
        (dst / file).unlink()
    return inventory(dst) == a


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="cmd")
    r = commands.add_parser("rules")
    r.add_argument("action", choices=["check", "pull", "collect"], default="check", nargs="?")
    m = commands.add_parser("skill")
    m.add_argument("store", type=Path)
    m.add_argument("name")
    m.add_argument("--direction", choices=["backup", "restore"], default="backup")
    m.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    cursor = Path.home() / ".cursor"
    if not (cursor / "skills-repo/.git").exists():
        parser.error("missing repository")
    if args.cmd == "rules":
        return rules(cursor, args.action)
    return mirror(cursor, args.store, args.name, args.direction, args.apply)


if __name__ == "__main__":
    try:
        sys.exit(0 if main() else 1)
    except (ValueError, OSError) as exc:
        print("BLOCK", exc, file=sys.stderr)
        sys.exit(2)
