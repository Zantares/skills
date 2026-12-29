# Reference

Example only. The ids, paths and hex below come from one past migration (Cursor, host `mlc09`, `/home/luteng` → `/home/teng.lu`). Never reuse them; always take the ids from the discover output on the machine being fixed.

## Example pair

| Role | Value |
|------|--------|
| SSH host | `mlc09` |
| OLD path | `/home/luteng` |
| NEW path | `/home/teng.lu` |
| OLD workspace id | `fcb79932691a7c545711254f250a7d1e` |
| NEW workspace id | `5922db438f27b34d5a63fe374333a8f5` |

Authority forms for that host:

- `folder` / `uri.external`: `ssh-remote%2B7b22686f73744e616d65223a226d6c633039227d`
- `uri.authority` / `remoteAuthority`: `ssh-remote+7b22686f73744e616d65223a226d6c633039227d`
- the hex decodes to `{"hostName":"mlc09"}`

Decode or encode the hex with any tool, for example Python:

```python
bytes.fromhex("7b22686f73744e616d65223a226d6c633039227d").decode()
'{"hostName":"mlc09"}'.encode().hex()
```

## Out of scope

- Merging remote agent transcripts.
- Rewriting conda or settings paths that mention the old home.
- Migrating history between different SSH hosts or machines.
