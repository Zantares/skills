# Personal Skills Backup

Git backup and history for personal skills, and the sync channel for user-level rules.

- **Skills** are cloud-synced by Grok Build (user Agent Store, "Sync Skills for Cloud Agents") and that copy is the source of truth. This repo is a one-way backup with history: each subdirectory (except `rules/` and `codex/`, with a regular SKILL.md) is one skill, `<skill>/SKILL.md`.
- **Rules**: `~/.cursor/rules/*.mdc` stay on each machine and are not synced by Grok Build, so `rules/*.mdc` here is how they move between machines.

```
~/.cursor/
├── skills-repo/                # this git repo
│   ├── rules/*.mdc             # rules (synced with ~/.cursor/rules/)
│   └── <skill>/SKILL.md        # skill backups
├── rules/                      # live rules
└── .skill-sync-state/rules/    # per-machine rules baseline, NOT in git
```

## Local setup

```bash
git clone git@github.com:Zantares/skills.git ~/.cursor/skills-repo
```

### Codex on a new machine

Review the clone, then run the following commands with Python 3.9 or later.

```bash
cd ~/.cursor/skills-repo
python3 skill-sync/scripts/codex_links.py --apply
python3 skill-sync/scripts/codex_links.py
```

Start a new Codex session. Each personal skill, including skill-sync, is linked under `~/.agents/skills/`. The global `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`) points to `codex/AGENTS.md`. Changes to that file are Git changes. Keep machine-specific settings, transcripts, credentials and caches outside this repository. A local nonempty AGENTS.override.md takes precedence.

The check command writes nothing. Deployment preserves conflicting files and foreign links. Review stale links manually. Run **更新skill** to fetch updates and link new skills. Without a Cursor store, Codex still uses the Git copies. To update an older cloud copy of the synchronizer, use **用仓库 skill-sync** from a session with access to the store after reviewing the differences.

### Migrating from the legacy layout

In the Cursor era this repo lived at `~/.cursor/skills/`. That directory is scanned for local skills, and turning on cloud skill sync moves its contents into the Agent Store, so the repo must not live there. On a machine with the old layout, say **更新skill**: `skill-sync` moves the repo to `~/.cursor/skills-repo/`.

If `~/.cursor/skills/` exists but is not a git repo, it holds your live skills (cloud sync is off) and is left alone.

## Usage

Sync is driven by the `skill-sync` skill. In a chat say:

| Command | Action |
|---------|--------|
| **初始化skill** / init skill | Prepare the repository and link Codex skills and global instructions |
| **更新skill** / pull skill | Pull from GitHub, refresh Codex links, sync rules, report skill differences (skills are distributed by cloud sync, not by this repo) |
| **提交skill** / commit skill | Review Codex global instructions, pull, then mirror skills into this repo (including deletions/renames) and collect rule changes, commit and push |
| **检查skill** / **检查rule** | Compare only, no changes |
| **用本地** / **用仓库** `<item>` | Resolve a blocked item: keep the live version, or restore the repo version (**强制部署** = 用仓库) |

Details are maintained only in `skill-sync/SKILL.md`.

## Notes

- Never mix in the built-in directory `~/.cursor/skills-cursor/`.
- Restore a deleted skill: `git checkout <commit>^ -- <name>`, then **用仓库** `<name>`.
- Do not copy files by hand; unsynced local edits could be overwritten.
