---
name: skill-sync
description: Back up personal skills and sync user rules with the Git repo ~/.cursor/skills-repo (GitHub Zantares/skills). Skills are cloud-synced by Grok Build (user Agent Store) and are the source of truth; Git is backup and history. Rules (~/.cursor/rules/*.mdc) are local-only and synced via Git with a three-way baseline. Pull when the user says "更新skill" / "pull skill" (also 同步skill, 拉取skill). Commit and push when the user says "提交skill" / "commit skill" (also 推送skill). Also 检查skill / 检查rule, 用本地 / 用仓库 / 强制部署 to resolve conflicts. Migrates the legacy layout (repo at ~/.cursor/skills). Never auto-merges. Linux/macOS only.
---

# Skill Sync

只在用户明确使用下列触发词时执行，不要因无关请求触发。

## 同步模型

| 对象 | 真源（live） | 跨机器同步 | Git 的作用 |
|------|--------------|------------|------------|
| **Skill** | 用户 Agent Store 的 `skills/<name>/`（路径见上下文 “Available persistent agent stores” 中 user's personal store，记为 `$STORE_SKILLS`） | Grok Build 云端同步（「Sync Skills for Cloud Agents」） | 备份与版本历史：store → repo 单向镜像 |
| **Rule** | `~/.cursor/rules/*.mdc` | 无（官方说明本机文件不同步） | 唯一同步通道：三方比较双向同步 |

- 仓库 `$REPO` = `~/.cursor/skills-repo/`：skills 在 `<name>/`，rules 在 `rules/*.mdc`。
- 本机状态（**不入库**），目录 `~/.cursor/.skill-sync-state/`：
  - `rules/`：rules 基线（上次同步成功的内容）。
  - `skills-synced`：一个 commit 哈希 `SYNCED`，表示本机 store 上次与仓库完全对齐时的仓库提交。`SYNCED..HEAD` 即「本机尚未对齐的、其他机器提交的 skill 改动」。文件缺失时以本次拉取前的 `OLD` 代替。Skill 不需要内容基线。
- `~/.cursor/skills-cursor/`（内置 skill）永远不碰。

### 确定 skill 的 live 位置

- 上下文列出 user store 且其 `skills/` 有内容 → live = `$STORE_SKILLS`（云同步已开启）。
- 否则若 `~/.cursor/skills/` 存在且**不是 git 仓库** → 云同步已关闭（关闭时 Grok Build 会把 skill 移回该目录），live = `~/.cursor/skills/`，告知用户后照常处理。
- 两处都没有 skill → 跳过 skill 部分并告知用户，rules 照常处理；**绝不**据此从仓库删除 skill。

## 旧布局迁移（每个模式开始前检查）

Cursor 时期备份仓库放在 `~/.cursor/skills/`。该目录既是本机 skill 扫描目录，也是开启云同步时会被**整体移入** store 的目录，仓库不能放在这里。现在仓库固定在 `~/.cursor/skills-repo/`。

| 情形 | 处理 |
|------|------|
| `~/.cursor/skills/` 是本仓库（有 `.git`，`origin` 指向 `Zantares/skills`），`$REPO` 不存在 | `mv ~/.cursor/skills ~/.cursor/skills-repo`，未提交改动随之保留 |
| 上述旧仓库与 `$REPO` 同时存在 | 旧仓库无未提交改动、无未推送 commit（`git log @{u}..`）时，展示后经用户确认删除；否则停止，让用户决定 |
| `~/.cursor/skills/` 存在但不是 git 仓库 | 这是 live skill 目录（云同步关闭），**不删除**；若与 store 有同名 skill，仅报告 |
| 没有任何仓库 | `git clone git@github.com:Zantares/skills.git ~/.cursor/skills-repo` |

任何 `rm -rf` 前必须展示将删除的内容并获得用户确认。旧仓库中跟踪的 `rules/.baseline/` 已废弃。

## 触发词

| 用户说 | 动作 |
|--------|------|
| **更新skill** / pull skill / 同步skill / 拉取skill | 模式 P |
| **提交skill** / commit skill / 推送skill | 模式 C（内含一次模式 P） |
| **检查skill** / **检查rule** / check rules | 模式 K：只比较，不写文件、不跑 git 写操作 |
| **用本地** `<item>` / **用仓库** `<item>`（**强制部署** `<item>` 等同用仓库） | 解决某个 BLOCK 项，见「冲突解决」 |

## 前置检查

1. 完成旧布局迁移；`git -C $REPO rev-parse --git-dir` 成功；`origin` 缺失时先告知用户再设为 `git@github.com:Zantares/skills.git`。
2. `BR=$(git -C $REPO rev-parse --abbrev-ref HEAD)`，后续一律用 `$BR`。
3. 仓库工作区应干净；有未提交改动时先展示，问用户是并入本次提交还是先处理。
4. 认证或网络失败就报告并停止，不猜测凭据。

## 模式 P：更新skill

1. 记 `OLD=$(git -C $REPO rev-parse HEAD)`，然后 `git fetch origin` 与 `git pull --ff-only origin "$BR"`，记 `NEW`。读取 `SYNCED`（缺失则 `SYNCED=$OLD`）。
2. **Rules**：按下方 rules 三方表的「更新」列处理。
3. **Skills**：**不写 store**（跨机器分发由云同步负责）。逐个比较 store 与 repo，只报告：
   - 相同；
   - 不同，且在 `SYNCED..NEW` 中被修改（`git diff --name-only $SYNCED $NEW -- <name>` 非空）→「仓库有更新版本」，通常等待云同步即可；确需立即采用时用「用仓库」；
   - 其余不同 →「本地有未备份的修改」，下次提交会镜像进仓库。
4. 所有 skill 都相同时，写入 `SYNCED=$NEW`；否则保持不变。

## 模式 C：提交skill

1. 先执行模式 P（拉取并处理 rules），得到 `SYNCED` 与 `NEW`。
2. **Rules**：按三方表「提交」列收集。
3. **Skills**：store → repo 镜像。对每个 skill：
   - store 与 repo 相同 → 跳过；
   - 不同（含仅一侧存在），且该 skill 在 `SYNCED..NEW` 中被修改 → **BLOCK**（其他机器提交过更新，store 可能尚未收到云同步，或两台机器并发修改）；
   - 其余：更新或新增用 `rsync -a --delete $STORE_SKILLS/<name>/ $REPO/<name>/`；store 已删除或改名的 skill 用 `git rm -r` 从仓库删除（改名 = 旧名删除 + 新名新增）。
   - **删除保护**：store 为空、或本次要删除的 skill 不少于现有数量一半时，停止并请用户确认。
4. 展示 `git status --short` 与 `git diff --stat`，**删除项单独列出**；只暂存仓库内变更（遵守 `.gitignore`）。无变更则说明并停止。
5. 简短提交信息，`git push origin "$BR"`。用户说「提交skill」即授权 commit 与推送到 `$BR`；工具层拦截时申请审批，**不要**改分支、改 remote 或 force push。push 被拒（期间远端又有新提交）时，回到第 1 步重来一次。
6. 推送成功且没有未解决的 skill BLOCK 时，写入 `SYNCED=<新 HEAD>`；有 BLOCK 则保持不变，保证该 skill 下次仍受保护。

## Rules 三方比较

A = `~/.cursor/rules/<f>`，B = `$REPO/rules/<f>`，base = 本机基线，用 `diff -q` 比较。

| 状态 | 更新（P） | 提交（C） |
|------|-----------|-----------|
| A == B | 跳过；`base := B` | 同左 |
| A == base，B != base（仓库更新） | 部署 B → A；`base := B` | （已由 P 处理） |
| B == base，A != base（本地修改） | 跳过；报告待提交 | 收集 A → B；`base := A` |
| A、B 都与 base 不同 | **BLOCK** | **BLOCK** |
| 无基线且 A != B | **BLOCK** | **BLOCK** |
| 仅 B，无基线（其他机器新增） | 部署 B → A；`base := B` | （已由 P 处理） |
| 仅 B，有基线（本地已删除） | **BLOCK** | **BLOCK** |
| 仅 A，无基线（本地新增） | 跳过；报告待提交 | 收集 A → B；`base := A` |
| 仅 A，有基线（其他机器已删除） | **BLOCK** | **BLOCK** |

文件复制成功后才更新基线。基线缺失时按表中「无基线」行处理（首次运行若 A == B 直接建立基线）。

## 冲突解决

遇到 BLOCK：**该项不做任何写入**，其余项照常完成；最后集中展示每个 BLOCK 项的 `diff -ru A B`（skill 另附 `git log --oneline $SYNCED..$NEW -- <name>`），说明两侧分别改了什么，然后让用户选择：

| 用户选择 | Rule | Skill |
|----------|------|-------|
| **用本地** `<item>` | A → B，`base := A`；之后提交 | store → repo；之后提交 |
| **用仓库** `<item>`（= 强制部署） | B → A，`base := B` | repo → store（覆盖 store 中该 skill） |
| 手工合并 | 用户编辑 live 后说「用本地 `<item>`」 | 同左（编辑 store 中的文件） |

- 「用仓库」会覆盖 live 中的本地修改，执行前再确认一次。
- 若在提交流程中被 BLOCK，解决后继续完成该次提交（重新展示 status 后 commit / push）。
- 恢复仓库里已删除的 skill：`git -C $REPO checkout <commit>^ -- <name>`，再「用仓库 `<name>`」。
- 不自行选边；不 merge / rebase / stash / reset / force push；不通过编辑文件替用户合并。

## 模式 K：检查

报告旧布局残留、skill live 位置，以及每个 item 的状态（相同 / 仓库更新 / 本地修改 / 冲突 / 待删除），不做任何写入。

## Git 失败处理

| 情形 | 告知用户 |
|------|----------|
| 非快进（本地与远端分叉） | 展示两侧 `git log --oneline -3`，让用户选择：重置到远端，或自行合并 |
| 未提交改动阻碍 pull | 展示改动，由用户决定提交还是丢弃 |
| 认证 / 网络错误 | 检查 SSH key、`git remote -v`、GitHub 权限 |

## 汇报格式

**Action** / **Result**（success / blocked）/ **Details**（迁移、commit 范围、各 item 状态、删除项、BLOCK 项及 diff 摘要）/ **Next step**（仅在被阻塞或有后续建议时）。

不提交密钥、`.env`、凭据；暂存前看过 `git status`。
