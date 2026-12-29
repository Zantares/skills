"""Check Codex links by default. Use --apply after reviewing the repository."""
import argparse
import os
from pathlib import Path
import tempfile
import stat
import sys


def indirect(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def points_to(link, source):
    # resolve() can leave a broken Windows junction unresolved.
    target = os.readlink(link)
    if os.name == "nt":
        target = target.removeprefix("\\\\?\\")
    return (link.parent / target).resolve() == source.resolve()


def directory_link(dest, source):
    if os.name == "nt":
        # Local NTFS junctions do not require developer mode or symlink privileges.
        import _winapi
        _winapi.CreateJunction(str(source), str(dest))
    else:
        dest.symlink_to(source, target_is_directory=True)


def windows_instructions(dest, source, apply):
    # A hard link would stop following the repository after a git checkout.
    base = source.parents[2] / ".skill-sync-state" / "codex" / "AGENTS.md"
    if indirect(base) or indirect(base.parent) or indirect(base.parent.parent):
        print("BLOCK indirect baseline", base)
        return False
    desired = source.read_bytes()
    previous = base.read_bytes() if base.is_file() else None
    current = dest.read_bytes() if dest.is_file() else None
    if dest.exists() and (current is None or
                           (current != desired and (previous is None or current != previous))):
        print("BLOCK local instructions", dest)
        return False
    if current is None and previous is not None:
        print("BLOCK deleted local instructions", dest)
        return False
    if current == desired and previous == desired:
        print("OK managed copy", dest)
        return True
    if not apply:
        print("PENDING managed copy", dest)
        return False
    for path, old in ((dest, current), (base, previous)):
        if old == desired:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / "new"
            staged.write_bytes(desired)
            if indirect(path) or (path.read_bytes() if path.exists() else None) != old:
                print("BLOCK changed during setup", path)
                return False
            if old is None:
                staged.rename(path)  # Windows rename fails if the target exists
            else:
                staged.replace(path)
    print("COPIED", dest)
    return True


def reconcile(dest, source, apply, adopt=False):
    if indirect(source) or not source.exists():
        print("BLOCK missing or indirect source", source)
        return False
    if indirect(dest):
        if points_to(dest, source):
            print("OK", dest)
            return True
        print("BLOCK foreign link", dest)
        return False
    if adopt and os.name == "nt":
        return windows_instructions(dest, source, apply)
    if dest.exists():
        if not (adopt and dest.is_file() and dest.read_bytes() == source.read_bytes()):
            print("BLOCK existing local item", dest)
            return False
        if not apply:
            print("IDENTICAL regular file, ready to link", dest)
            return False
        # Replace only the verified identical regular file, without a missing-file window.
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            link = Path(tmp) / "link"
            link.symlink_to(source)
            if indirect(dest) or dest.read_bytes() != source.read_bytes():
                print("BLOCK changed during setup", dest)
                return False
            link.replace(dest)
    elif apply:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            directory_link(dest, source)
        else:
            dest.symlink_to(source)
    else:
        print("MISSING", dest)
        return False
    print("LINKED", dest)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--skills-only", action="store_true", help="leave global instructions untouched")
    args = parser.parse_args()
    if not (sys.platform.startswith("linux") or os.name == "nt"):
        parser.error("supported platforms: Windows and Linux")
    home = Path.home()
    repo = home / ".cursor/skills-repo"
    skills = home / ".agents/skills"
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    if not (repo / ".git").exists() or not (repo / "skill-sync/SKILL.md").is_file():
        parser.error("missing skills repository")
    if indirect(repo) or indirect(skills.parent) or not codex.is_absolute() or indirect(skills) or skills.resolve() == repo.resolve():
        parser.error("check CODEX_HOME and ~/.agents/skills layout")
    override = codex / "AGENTS.override.md"
    if override.is_file() and override.stat().st_size:
        print("WARN global override takes precedence", override)
    rules = repo / "codex/AGENTS.md"
    if not args.skills_only and (indirect(rules.parent) or not rules.is_file() or not rules.stat().st_size):
        parser.error("missing or invalid codex/AGENTS.md")
    ok = args.skills_only or reconcile(codex / "AGENTS.md", rules, args.apply, adopt=True)
    for item in sorted(repo.iterdir()):
        if item.name.startswith(".") or item.name in {"codex", "rules"}:
            continue
        manifest = item / "SKILL.md"
        if indirect(item) or (item.is_dir() and indirect(manifest)):
            print("BLOCK indirect skill", item)
            ok = False
        elif manifest.is_file():
            ok &= reconcile(skills / item.name, item, args.apply)
    if skills.is_dir():
        for link in skills.iterdir():
            if indirect(link) and points_to(link, repo / link.name):
                if not (link / "SKILL.md").is_file():
                    print("STALE review before removing", link)
                    ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as exc:
        print("BLOCK", exc, file=sys.stderr)
        raise SystemExit(1)
