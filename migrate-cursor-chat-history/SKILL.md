---
name: migrate-cursor-chat-history
description: >-
  Restore Chat History, @-mention list, and Agents sidebar in Cursor or Grok
  Build after a Remote-SSH home/path rename. Discovers matching workspace ids
  and rebinds composerHeaders.workspaceId. Use when History is empty or @ only
  shows New Chat after a remote path change, while search still finds old chats.
---

# Migrate Chat History (Remote-SSH path rename)

## Where this runs

The data lives on the **Windows client**, not on the Linux host the user is connected to. The agent usually cannot run the scripts itself: guide the user to run them in Windows PowerShell, and interpret the output they paste back. Never touch the database from the remote side.

## Principle

The same SSH host with a new remote path gets a **new workspace id**. Chat bodies are not lost: they stay in the global `state.vscdb`. What breaks is the filter. History, the @ list and the Agents sidebar only show conversations whose `composerHeaders.workspaceId` equals the current workspace id. The fix is to rebind that column from the old id to the new id, once.

## Data model (product-independent)

These rules hold regardless of whether the app is called Cursor or Grok Build. If any of them does not hold, **stop and re-check the model**; do not adapt the write steps on the fly.

- **Data root.** A VS Code fork stores data under `%APPDATA%\<Product>\User\` (sometimes `%LOCALAPPDATA%`). The product name may change after a rebrand, so the scripts locate the root by content, not by name: any directory that contains `User\globalStorage\state.vscdb`. If several roots match, the user picks the one whose History is broken.
- **Global database.** `<root>\User\globalStorage\state.vscdb` is a SQLite file, normally in WAL mode, with the companion files `state.vscdb-wal` and `state.vscdb-shm`. Relevant tables:
  - `composerHeaders`: one row per conversation. Columns used: `composerId`, `workspaceId`, `isArchived`, `recency`, `value` (JSON).
  - `ItemTable` and `cursorDiskKV`: key/value tables. Gate keys: `composer.composerHeaders.tableGateEnabled` and `composer.composerHeaders.migratedToTable`. If the gates are off, the app may not read `composerHeaders` at all.
- **Workspace mapping.** `<root>\User\workspaceStorage\<workspaceId>\workspace.json` contains `folder`, a URI such as `vscode-remote://ssh-remote%2B<hex>/<remote path>`. Decoding the hex gives JSON like `{"hostName":"mlc09"}`.
- **Authority encoding.** In `folder` and `uri.external` the `+` is percent-encoded: `ssh-remote%2B<hex>`. In the parsed fields `uri.authority` and `remoteAuthority` it is literal: `ssh-remote+<hex>`. Mixing the two makes the app treat the conversation as belonging to another host.
- **Lock.** While the app is running it keeps the database open. The reliable test that it has exited is that `state.vscdb` can be opened exclusively; a process name is only a hint and may change after a rebrand.

## Main flow

```
- [ ] 1. Discover data roots and OLD/NEW workspace ids
- [ ] 2. Verify one OLD and one NEW on the same SSH host, with the old and new paths
- [ ] 3. Quit the app fully, then bind
- [ ] 4. Reopen the same SSH host at the NEW path and check History / @
```

### 1) Discover (read-only)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\discover-cursor-workspaces.ps1
```

Optional: `-PathFilter teng.lu` to show only matching paths, `-DataRoot <dir>` to inspect one root.

### 2) Verify

- OLD and NEW are in the same data root and carry the same `ssh-remote%2B<hex>` host. The paths are the previous and the current remote home.
- Do not merge different SSH hosts or different roots.
- If the OLD workspace directory has already been deleted, pass the old folder URI with `-OldFolderUri 'vscode-remote://ssh-remote%2B<hex>/<old path>'`.

### 3) Bind

The user fully quits the app (all windows), then runs:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\fix-composerheaders-table-workspace.ps1 -OldId <OLD> -NewId <NEW>
```

Before writing, the script checks each of the following and aborts if a check fails:

- The data root is found and is unambiguous; otherwise it asks for `-DataRoot`.
- The database is not held open.
- `composerHeaders` still has the expected columns.
- The gate keys are not explicitly off.
- OLD and NEW belong to the same host.
- At least one OLD row exists. It prints the counts and asks for Y/N.

The write itself:

1. Back up `state.vscdb` and its WAL files to `Desktop\chat_history_backup_<timestamp>\`.
2. In one transaction, `UPDATE composerHeaders SET workspaceId=NEW WHERE workspaceId=OLD`.
3. Patch `workspaceIdentifier` inside `value`. Path replacement only matches at path boundaries, so `/home/luteng` never touches `/home/luteng2`. Authority encoding is corrected to the forms above.
4. Checkpoint the WAL, run `PRAGMA integrity_check`, and remove leftover `-wal` and `-shm` files so old pages cannot be replayed.
5. It does not touch `cursorDiskKV` or chat message bodies.

### 4) Confirm

Connect through the same SSH host, open the NEW path, and check History and @. If the result is wrong, quit the app, delete the current `state.vscdb-wal` and `-shm`, and copy the backup `state.vscdb` (plus its `-wal` and `-shm` if the backup has them) back into `globalStorage`.

## If the model does not match

Stop and report the evidence, rather than guessing:

- No root with a `composerHeaders` table was found. The app may store chats somewhere else, or under a different layout.
- The columns differ, or the gate keys are off.
- OLD rows exist but History is still empty after the bind. A filter other than `workspaceId` may be in play.

Example ids and decoded authority: [reference.md](reference.md).
