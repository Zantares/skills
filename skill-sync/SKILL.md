---
name: skill-sync
description: Sync personal skills and user rules between their live locations and the Git backup repo ~/.cursor/skills-repo (GitHub Zantares/skills). Skills live in the user Agent Store and are the source of truth; Git is backup and history. Rules live in ~/.cursor/rules. Pull when the user says "更新skill" / "pull skill" (also 同步skill, 拉取skill). Commit and push when the user says "提交skill" / "commit skill" (also 推送skill). Also 检查skill / 检查rule, 强制部署. Migrates the legacy Cursor-era layout (repo at ~/.cursor/skills) on first run. Uses a local three-way baseline so local edits are never silently overwritten; on conflicts, explain options and never auto-merge. Linux/macOS only.
---

# Skill Sync

把「本机生效位置」与 Git 备份仓库双向同步。只在用户明确使用下列触发词时执行，不要因无关请求触发。

## 位置

| 角色 | 路径 |
|------|------|
| **Skill 真源（live）** | 用户 Agent Store 的 `skills/<name>/`（路径见上下文 “Available persistent agent stores” 中 user's personal store；下文记为 `$STORE_SKILLS`） |
| **Rules 真源（live）** | `~/.cursor/rules/*.mdc` |
| Git 备份仓库（`$REPO`） | `~/.cursor/skills-repo/`（skills 在 `<name>/`，rules 在 `rules/*.mdc`） |
| 本机基线（**不入库**） | `~/.cursor/.skill-sync-state/{skills,rules}/` |
| 旧布局（**应不存在**） | `~/.cursor/skills/` |

- 同步对象（item）：每个 skill 目录、每个 rule 文件。`~/.cursor/skills-cursor/`（内置 skill）永远不碰。
- 若 Agent Store 未挂载，skill 部分跳过并告知用户，rules 照常处理。
- 基线记录「本机上次成功同步的内容」，是每台机器各自的状态，**不能提交进 git**。缺失时按下表「无基线」行处理，用 `mkdir -p` 创建。

## 旧布局迁移（每个模式开始前先检查）

Cursor 时期，个人 skill 从 `~/.cursor/skills/` 加载，备份仓库也放在那里。Grok Build 改为从 Agent Store 加载后，`~/.cursor/skills/` 仍可能被当作本机 skill 目录扫描，仓库里的旧副本会与 store 同名并存。因此**以 Agent Store 为准**，仓库移到 `~/.cursor/skills-repo/`，旧目录删除。其他机器第一次运行本 skill 时按下表迁移：

| 情形 | 处理 |
|------|------|
| 仅 `~/.cursor/skills/` 存在，且是本仓库（有 `.git`，`origin` 指向 `Zantares/skills`） | `mv ~/.cursor/skills ~/.cursor/skills-repo`，未提交改动随之保留，然后继续当前模式 |
| 两者都存在 | 旧路径是残留。若旧路径无未提交改动（`git status --short`）、无未推送 commit（`git log @{u}..`），展示后经用户确认删除；否则停止，展示差异让用户决定 |
| `~/.cursor/skills/` 存在但不是 git 仓库（Cursor 时期的本地 skill） | 逐个与 store 比较：store 已有且相同的可删；store 没有或内容不同的列出来，询问是否导入 store。处理完再经确认删除旧目录 |
| 两者都不存在 | `git clone git@github.com:Zantares/skills.git ~/.cursor/skills-repo` |

- `mv` 不丢数据，可直接执行；任何 `rm -rf` 前必须展示将删除的内容并获得用户确认。
- 旧仓库里被跟踪的 `rules/.baseline/` 已废弃，随拉取被删除，不再作为基线使用。迁移后本机基线为空，按「无基线」规则重新建立。

## 触发词

| 用户说 | 动作 |
|--------|------|
| **更新skill** / pull skill / 同步skill / 拉取skill | 模式 P：拉取并部署 repo → live |
| **提交skill** / commit skill / 推送skill | 模式 C：收集 live → repo，提交并推送 |
| **检查skill** / **检查rule** / check rules | 模式 K：只比较，不复制、不跑 git 写操作 |
| **强制部署** + 对象名 | 模式 F：用户已手工合并或接受丢弃本地修改后，repo → live 并刷新基线 |

## 三方比较（核心）

对每个 item，取 A = live，B = repo，base = 本机基线，用 `diff -rq` 比较内容。

| 状态 | 模式 P（拉取后） | 模式 C（提交前） |
|------|------------------|------------------|
| A == B | 跳过；`base := B` | 跳过；`base := B` |
| A == base，B != base（repo 更新） | **部署** B → A；`base := B` | 不收集；提示先「更新skill」 |
| B == base，A != base（本地更新） | 跳过；提示有待提交的本地修改 | **收集** A → B；`base := A` |
| A、B 均与 base 不同且 A != B | **BLOCK** | **BLOCK** |
| 无基线且 A != B | **BLOCK**（无法判断方向） | **BLOCK** |
| 仅 A 存在 | 若有基线：BLOCK（可能已在 repo 删除）；否则跳过 | 收集 A → B（新增） |
| 仅 B 存在（**skill**） | 不部署；有基线说明 store 已删除或改名，提示下次提交会从仓库删除；无基线则询问：导入 store 还是从仓库删除 | **从仓库删除**（`git rm -r`）并删除基线；提交前在报告中列出 |
| 仅 B 存在（**rule**） | 部署 B → A（新增） | 若有基线：BLOCK（可能已在本地删除）；否则跳过 |

- **Skill 以 store 为准**：store 里删除或改名的 skill，提交时同步删除仓库里的旧目录（改名表现为「旧名仅 B 存在 + 新名仅 A 存在」）。git 历史保留旧版本，恢复方式：`git -C $REPO checkout <commit>^ -- <name>`。
- **BLOCK**：展示 `diff -ru A B`，让用户合并或指定方向，然后用「提交skill」（保留 live）或「强制部署」（采用 repo）。不自行选边。
- 除上表的 skill 删除外，**不自动删除任何一侧的文件**；其余孤儿项只报告。
- 复制目录用 `rsync -a --delete <src>/ <dst>/`（仅作用于单个 item 内部）；单文件用 `cp -f`。复制成功后才更新基线。
- 首次使用、均无基线时，A 与 B 内容相同则直接建立基线。

## 前置检查

1. 先完成「旧布局迁移」。
2. `git -C $REPO rev-parse --git-dir` 成功；`origin` 已配置。缺失时先告知用户，再设为 `git@github.com:Zantares/skills.git`。
3. 当前分支 `BR=$(git -C $REPO rev-parse --abbrev-ref HEAD)`，后续命令一律用 `$BR`，不写死分支名。
4. SSH / HTTPS 认证可用。任一项不满足就报告缺什么并停止，不猜测凭据。

## 模式 P：更新skill

```bash
git -C $REPO status --short --branch
git -C $REPO fetch origin
git -C $REPO pull --ff-only origin "$BR"
```

然后按三方比较的「模式 P」列处理所有 skill 与 rule。

## 模式 C：提交skill

1. `git fetch origin`；若本地落后远端，停止并建议先「更新skill」（避免推送被拒，也避免把旧内容收集回 repo）。
2. 按「模式 C」列收集与删除；有 BLOCK 的 item 不处理，其余照常。
3. 把 `git status --short` 与 `git diff --stat` 给用户看（**待删除的 skill 单独列出**），再暂存仓库内全部变更（遵守 `.gitignore`）；不得暂存仓库外路径或 `skills-cursor/`。无变更则说明并停止。
4. 提交信息简短描述 skill / rule 变更，然后 `git push origin "$BR"`。

用户说「提交skill」即授权 commit 并推送到 `$BR`。若工具层拦截推送，向用户申请审批，**不要**改分支、改 remote 或 force push。

## 模式 K：检查

先检查旧布局是否残留，再做三方比较并按 item 报告状态（相同 / repo 更新 / 本地更新 / 冲突 / 待删除 / 孤儿）。用户要求处理时，询问方向：**部署**、**收集**或**强制部署**。

## 模式 F：强制部署

仅当用户明确说「强制部署」并指明对象。先说明会覆盖 live 中的本地修改，确认后 repo → live 并 `base := B`。

## 失败处理

出现下列情形时**停止并与用户讨论**，不要自行 merge / rebase / stash / reset / force push，也不要通过编辑文件解决冲突：

| 情形 | 告知用户 |
|------|----------|
| 本地未提交改动阻碍 pull | 先「提交skill」，或由用户自行 stash |
| 非快进（本地与远端分叉） | 展示两侧 `git log --oneline -3`，让用户选择：先提交本地、重置到远端，或自行合并 |
| push 被拒（远端领先） | 先「更新skill」再重试 |
| 认证 / 网络错误 | 检查 SSH key、`git remote -v`、GitHub 权限 |

## 汇报格式

- **Action** / **Result**（success / blocked）/ **Details**（是否迁移、commit 范围、各 item 状态、删除项、diff 摘要）/ **Next step**（仅在被阻塞或有后续建议时）。

## 安全

- 不提交密钥、`.env`、凭据；暂存前看过 `git status`。
- 冲突由人决定；不静默覆盖任何一侧有未同步修改的内容。
