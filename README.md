# Personal Skills Backup

Git backup and history for personal skills and user-level rules.

- **Skills** live in the user Agent Store (source of truth, Grok Build); this repo is the backup. Each subdirectory (except `rules/`) is one skill: `<skill>/SKILL.md`.
- **Rules**: `rules/*.mdc` are tracked here and deployed to `~/.cursor/rules/`.

```
~/.cursor/
├── skills-repo/            # this git repo
│   ├── rules/*.mdc         # rules (deployed to ~/.cursor/rules/)
│   └── <skill>/SKILL.md    # skill backups
├── rules/                  # live rules
└── .skill-sync-state/      # per-machine sync baseline, NOT in git
```

## Local setup

```bash
git clone git@github.com:Zantares/skills.git ~/.cursor/skills-repo
```

### Migrating from the legacy layout

In the Cursor era this repo lived at `~/.cursor/skills/`, which is also a local skill directory, so its copies could shadow the Agent Store versions. The repo now lives at `~/.cursor/skills-repo/` and `~/.cursor/skills/` should not exist.

On a machine that still has the old layout, just say **更新skill**: `skill-sync` moves the repo (`mv ~/.cursor/skills ~/.cursor/skills-repo`) and asks before deleting any leftover copy.

## Usage

Sync is driven by the `skill-sync` skill. In a chat say:

| Command | Action |
|---------|--------|
| **更新skill** / pull skill | Pull from GitHub, then deploy updated skills and rules to their live locations |
| **提交skill** / commit skill | Collect local skills and rules into this repo (skills deleted or renamed in the Agent Store are removed here), commit and push |
| **检查skill** / **检查rule** | Compare only, no changes |
| **强制部署** `<name>` | Overwrite live from repo after you merged or accept the repo version |

Details (migration, three-way comparison, conflict handling) are maintained only in `skill-sync/SKILL.md`.

## Notes

- Never mix in the built-in directory `~/.cursor/skills-cursor/`.
- Skills removed from the Agent Store are deleted from this repo on commit; restore with `git checkout <commit>^ -- <name>`. Nothing else is deleted automatically.
- Do not copy files by hand with `cp -f`; local edits that were not synced yet would be overwritten.
