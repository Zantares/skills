"""Check Codex links by default. Use --apply after reviewing the repository."""
import argparse
import os
from pathlib import Path
import tempfile


def reconcile(dest, source, apply, adopt=False):
    if source.is_symlink() or not source.exists():
        print("BLOCK missing or indirect source", source)
        return False
    if dest.is_symlink():
        if dest.resolve() == source.resolve():
            print("OK", dest)
            return True
        print("BLOCK foreign link", dest)
        return False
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
            if dest.is_symlink() or dest.read_bytes() != source.read_bytes():
                print("BLOCK changed during setup", dest)
                return False
            link.replace(dest)
    elif apply:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(source)
    else:
        print("MISSING", dest)
        return False
    print("LINKED", dest)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    home = Path.home()
    repo = home / ".cursor/skills-repo"
    skills = home / ".agents/skills"
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    if not (repo / ".git").exists() or not (repo / "skill-sync/SKILL.md").is_file():
        parser.error("missing skills repository")
    if not codex.is_absolute() or skills.is_symlink() or skills.resolve() == repo.resolve():
        parser.error("check CODEX_HOME and ~/.agents/skills layout")
    override = codex / "AGENTS.override.md"
    if override.is_file() and override.stat().st_size:
        print("WARN global override takes precedence", override)
    rules = repo / "codex/AGENTS.md"
    if rules.parent.is_symlink() or not rules.is_file() or not rules.stat().st_size:
        parser.error("missing or invalid codex/AGENTS.md")
    ok = reconcile(codex / "AGENTS.md", rules, args.apply, adopt=True)
    for item in sorted(repo.iterdir()):
        if item.name.startswith(".") or item.name in {"codex", "rules"}:
            continue
        manifest = item / "SKILL.md"
        if manifest.is_file() and not manifest.is_symlink():
            ok &= reconcile(skills / item.name, item, args.apply)
    if skills.is_dir():
        for link in skills.iterdir():
            if link.is_symlink() and Path(os.readlink(link)) == repo / link.name:
                if not (link / "SKILL.md").is_file():
                    print("STALE review before removing", link)
                    ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
