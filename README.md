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

Clone `git@github.com:Zantares/skills.git` into `.cursor/skills-repo` under your home directory. Install Git and Python 3.9+ on Windows or Linux.

### Codex on a new machine

Review the skills, Codex instructions and Cursor rules independently. From the repository root, use these commands to preview changes.

```powershell
# Windows PowerShell
python -B skill-sync/scripts/codex_links.py
python -B skill-sync/scripts/sync_files.py rules check
python -B skill-sync/scripts/test_sync.py
```

```bash
# Linux
python3 -B skill-sync/scripts/codex_links.py
python3 -B skill-sync/scripts/sync_files.py rules check
python3 -B skill-sync/scripts/test_sync.py
```

Append `--apply` to the first command to deploy Codex settings. Add `--skills-only` to skip global instructions. Change `rules check` to `rules pull` to deploy Cursor rules. Checks leave files unchanged. Start a new Codex session after installation.

Skills under `~/.agents/skills` use Linux symlinks or Windows junctions. Linux links `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`) to `codex/AGENTS.md`. Windows keeps a managed copy with a baseline under `~/.cursor/.skill-sync-state/codex/` unless already linked. Review local edits before updating. A nonempty AGENTS.override.md takes precedence. Keep machine settings, transcripts, credentials and caches outside Git. Cursor rules stay separate under `~/.cursor/rules/`.

Deployment preserves conflicting files and foreign links. Review stale links manually. Run **更新skill** to fetch updates and link new skills. Without a Cursor store, Codex still uses the Git copies. To update an older cloud copy of the synchronizer, use **用仓库 skill-sync** from a session with access to the store after reviewing the differences.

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
