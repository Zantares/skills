---
name: skill-sync
description: Share personal skills and global AGENTS.md between Codex machines via ~/.cursor/skills-repo, mirror Cursor Agent Store skills and sync Cursor rules. Use for 初始化skill / init skill, 更新skill / 同步skill / 拉取skill / pull skill, 提交skill / 推送skill / commit skill, 检查skill / 检查rule / check rules, 用本地 / 用仓库 / 强制部署. Windows and Linux only.
---

# Skill Sync

只在用户明确使用下列触发词时执行，不要因无关请求触发。

## Windows 和 Linux

需要 Git 和 Python 3.9+。先确认解释器能报告版本。使用 PowerShell 或 Bash 运行以下命令，后文的路径和变量表示逻辑操作。Windows 不需要 WSL、rsync 或管理员权限。

```powershell
$REPO = Join-Path $HOME '.cursor/skills-repo'
$PY = 'python'
$S = Join-Path $REPO 'skill-sync/scripts'
& $PY -B "$S/codex_links.py"
& $PY -B "$S/sync_files.py" rules check
```

Windows 若 PATH 尚未刷新，可将 $PY 设为已安装的 python.exe 完整路径，例如 `$PY = "$env:LOCALAPPDATA/Programs/Python/Python312/python.exe"`。Git 同理。迁移旧目录用 `Move-Item -LiteralPath` 和明确的目标路径。PowerShell 用 `$BR = git -C $REPO branch --show-current`，用单引号包住 `'@{u}..'`，每步检查 `$LASTEXITCODE`。不要把 Bash 命令替换、波浪号或重定向直接照搬到 PowerShell。

```bash
REPO="$HOME/.cursor/skills-repo"
S="$REPO/skill-sync/scripts"
python3 -B "$S/codex_links.py"
python3 -B "$S/sync_files.py" rules check
```

下文脚本参数接在对应脚本路径之后。检查使用 -B 避免写入字节码。模式 K 用 `git --no-optional-locks`。路径差异可用 `git diff --no-index -- <A> <B>`，退出码 1 表示有差异，超过 1 代表错误。只对存在的两个路径执行，单侧缺失单列。

## 同步模型

| 对象 | 真源（live） | 跨机器同步 | Git 的作用 |
|------|--------------|------------|------------|
| **Skill** | 用户 Agent Store 的 `skills/<name>/`（路径见上下文 “Available persistent agent stores” 中 user's personal store，记为 `$STORE_SKILLS`） | Grok Build 云端同步（「Sync Skills for Cloud Agents」） | 备份与版本历史：store → repo 单向镜像 |
| **Rule** | `~/.cursor/rules/*.mdc` | 无（官方说明本机文件不同步） | 唯一同步通道：三方比较双向同步 |

- 仓库 `$REPO` = `~/.cursor/skills-repo/`：skills 在 `<name>/`，rules 在 `rules/*.mdc`。
- 本机状态（**不入库**），目录 `~/.cursor/.skill-sync-state/`：
  - `rules/`：rules 基线（上次同步成功的内容）。
  - `skills-synced`：一个 commit 哈希 `SYNCED`，表示本机 store 上次与仓库完全对齐时的仓库提交。`SYNCED..HEAD` 即「本机尚未对齐的、其他机器提交的 skill 改动」。文件缺失时按首次同步处理。Skill 不需要内容基线。
- `~/.cursor/skills-cursor/`（内置 skill）永远不碰。

### 确定 skill 的 live 位置

- 上下文列出 user store 且其 `skills/` 有内容 → live = `$STORE_SKILLS`（云同步已开启）。
- 否则若 `~/.cursor/skills/` 存在且**不是 git 仓库** → 云同步已关闭（关闭时 Grok Build 会把 skill 移回该目录），live = `~/.cursor/skills/`，告知用户后照常处理。
- 两处都没有 skill → 跳过 skill 部分并告知用户，rules 照常处理；**绝不**据此从仓库删除 skill。

## 旧布局迁移（仅 I、P、C 可迁移，K 只报告）

Cursor 时期备份仓库放在 `~/.cursor/skills/`。该目录既是本机 skill 扫描目录，也是开启云同步时会被**整体移入** store 的目录，仓库不能放在这里。现在仓库固定在 `~/.cursor/skills-repo/`。

| 情形 | 处理 |
|------|------|
| `~/.cursor/skills/` 是本仓库（有 `.git`，`origin` 指向 `Zantares/skills`），`$REPO` 不存在 | 迁移整个旧目录到 $REPO，未提交改动随之保留 |
| 上述旧仓库与 `$REPO` 同时存在 | 旧仓库无未提交改动、无未推送 commit（`git log @{u}..`）时，展示后经用户确认删除；否则停止，让用户决定 |
| `~/.cursor/skills/` 存在但不是 git 仓库 | 这是 live skill 目录（云同步关闭），**不删除**；若与 store 有同名 skill，仅报告 |
| 没有任何仓库 | `git clone git@github.com:Zantares/skills.git "$REPO"` |

任何递归删除前必须展示将删除的内容并获得用户确认。旧仓库中跟踪的 `rules/.baseline/` 已废弃。

## Codex 共享

Codex 从 Git 工作树读取，无需访问 Cursor 云端。仅把非隐藏、非链接、直接含普通文件 SKILL.md 的仓库一级目录视为 Skill。保留 rules/ 和 codex/，所有比较、计数、镜像、删除均排除这两个目录。禁止用 ~/.agents/skills/ 当作 store，禁止对仓库根目录执行镜像删除。

- 个人 Skill 按名称链接到 ~/.agents/skills/<name>，包括 skill-sync 自身。**仅从 $REPO/skill-sync/SKILL.md 读取最新同步流程**。若 store 的 skill-sync 与仓库不同，单独 BLOCK，绝不默认用旧的云端版本覆盖同步器。用户选「用仓库 skill-sync」后才可按冲突流程将更新部署到可访问的 store。
- Codex 唯一同步的全局文件是 $REPO/codex/AGENTS.md，部署到 CODEX_HOME 下的 AGENTS.md（默认 ~/.codex/AGENTS.md）。可在仓库此文件维护通用开发习惯和脱敏经验。项目规则留在项目里。不要收集整个配置目录、原始历史、缓存、凭据、数据库、机器配置或 AGENTS.override.md。
- **检查**运行 上方 codex_links.py 命令。**部署**加 `--apply`。先审阅新增的 Skill 和全局规则。仅同步技能时检查和部署都加 `--skills-only`。Linux 使用符号链接，Windows 技能使用目录联接（Junction）。Windows 已有正确符号链接时保留，否则用受管理的普通 AGENTS.md 副本，基线在 ~/.cursor/.skill-sync-state/codex/AGENTS.md。仅内容与仓库一致或本地仍等于上次基线时自动刷新，本地改动和已删除的受管副本均 BLOCK。BLOCK、STALE、缺失项导致非零退出，逐项报告，勿覆盖异名目标、删旧链接或将不同内容打印到公共日志。报告 override 优先级。受沙箱限制时只为部署命令申请授权。
- Codex 全局文件若为不同内容的独立文件，先在本机比较，再等用户选择。用本地时仅将审阅后的内容写入仓库 codex/AGENTS.md 并重新部署。用仓库时先确认并将本地原件备份至仓库外，再部署。Linux 链接直接指向仓库，修改后工作树会变脏。Windows 副本不自动回写，人工合并后先使两侧内容相同，再执行 --apply 刷新基线。提交模式下仅有已审阅的 codex/AGENTS.md 修改时，可先单独提交该文件，再执行 P。若上游已分叉，遵循 Git 失败处理。缺失、空文件、意外链接或删除均不自动提交。

## 触发词

| 用户说 | 动作 |
|--------|------|
| **初始化skill** / init skill | 模式 I，准备仓库并部署 Codex 链接，已有仓库先执行 P |
| **更新skill** / pull skill / 同步skill / 拉取skill | 模式 P |
| **提交skill** / commit skill / 推送skill | 模式 C（内含一次模式 P） |
| **检查skill** / **检查rule** / check rules | 模式 K：只比较，不写文件、不跑 git 写操作 |
| **用本地** `<item>` / **用仓库** `<item>`（**强制部署** `<item>` 等同用仓库） | 解决某个 BLOCK 项，见「冲突解决」 |

## 前置检查

模式 K 直接进入只读检查，不克隆、不迁移、不联网。模式 I、P、C 执行以下检查。

1. 完成旧布局迁移；`git -C $REPO rev-parse --git-dir` 成功；`origin` 缺失时先告知用户再设为 `git@github.com:Zantares/skills.git`。
2. `BR=$(git -C $REPO rev-parse --abbrev-ref HEAD)`，后续一律用 `$BR`。
3. 仓库工作区应干净；有未提交改动时先展示，问用户是并入本次提交还是先处理。
4. 认证或网络失败就报告并停止，不猜测凭据。

## 模式 I：初始化skill

首次在新机器执行时按旧布局表准备仓库。新克隆先检查内容，再按 P 的规则表建立本机基线并部署 Codex 链接。已有仓库执行 P。检查后报告可用 Skill，提示新会话重新发现。无需初始化 Cursor 云端或复制 Skill。

## 模式 P：更新skill

1. 记 `OLD=$(git -C $REPO rev-parse HEAD)`，然后 `git fetch origin` 与 `git pull --ff-only origin "$BR"`，记 `NEW`。读取 `SYNCED`（缺失或不是 NEW 的祖先时，首次同步对不同项均 BLOCK，不执行区间比较）。
2. **Rules**：按下方 rules 三方表的「更新」列处理。
3. **Skills**：**不写 store**（跨机器分发由云同步负责）。逐个比较 store 与 repo，只报告：
   - 相同；
   - 不同，且在 `SYNCED..NEW` 中被修改（`git diff --name-only $SYNCED $NEW -- <name>` 非空）→「仓库有更新版本」，通常等待云同步即可；确需立即采用时用「用仓库」；
   - 其余不同 →「本地有未备份的修改」，下次提交会镜像进仓库。
4. 仅在能读取非空 live 且全部相同时写入 `SYNCED=$NEW`。
5. 即使无 store 也执行 Codex 部署。若拉取改变了同步器，先重读仓库版本。

## 模式 C：提交skill

1. 先执行模式 P（拉取并处理 rules），得到 `SYNCED` 与 `NEW`。
2. **Rules**：按三方表「提交」列收集。
3. **Skills**：无有效 live 时跳过此步，仍处理 Codex 与 rules。缺失有效基线或 skill-sync 自身不同时，对相应差异执行 BLOCK。其余 store → repo 镜像。对每个 skill：
   - store 与 repo 相同 → 跳过；
   - 不同（含仅一侧存在），且该 skill 在 `SYNCED..NEW` 中被修改 → **BLOCK**（其他机器提交过更新，store 可能尚未收到云同步，或两台机器并发修改）；
   - 其余：更新或新增用 下方单项同步命令；store 已删除或改名的 skill 用 `git rm -r` 从仓库删除（改名 = 旧名删除 + 新名新增）。
   - **删除保护**：store 为空、或本次要删除的 skill 不少于现有数量一半时，停止并请用户确认。
4. 展示 `git status --short` 与 `git diff --stat`，**删除项单独列出**；只暂存仓库内变更（遵守 `.gitignore`）。工作树无变更也要检查未推送提交，确认属于本次同步后才推送。
5. 有暂存改动才提交。简短提交信息，`git push origin "$BR"`。用户说「提交skill」即授权 commit 与推送到 `$BR`；工具层拦截时申请审批，**不要**改分支、改 remote 或 force push。push 被拒（期间远端又有新提交）时，回到第 1 步重来一次。
6. 重新部署并检查 Codex 链接。仅推送成功且非空 live 与仓库完全一致时，写入 `SYNCED=<新 HEAD>`；有 BLOCK 则保持不变，保证该 skill 下次仍受保护。

## 单项同步命令

只在通过模式 C 的基线、变更、删除比例和 skill-sync 自身检查后执行备份。先运行 sync_files.py 的 `skill "<live 目录绝对路径>" "<name>"`，列出待写入和删除的文件。退出码 0 相同，1 有差异，2 出错。看过清单后原命令加 `--apply` 执行。恢复时预览和执行均加 `--direction restore`，遵循下方「用仓库」确认规则。每次仅处理一个普通 Skill 目录，拒绝链接、重解析点和受保护目录。整项删除仍按 C 的 git rm 流程。目录结构冲突或部分失败要重新比较，不推进基线。

## Rules 三方比较

A = `~/.cursor/rules/<f>`，B = `$REPO/rules/<f>`，base = 本机基线，按字节比较。运行 sync_files.py 的 `rules check` 预览，P 用 `rules pull`，C 在 P 后用 `rules collect`。BLOCK 返回 1，错误返回 2。只处理 *.mdc，不复制到 Codex。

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

遇到 BLOCK：**该项不做任何写入**，其余项照常完成；最后集中展示每个 BLOCK 项的 `git diff --no-index -- A B`（skill 另附 `git log --oneline $SYNCED..$NEW -- <name>`），说明两侧分别改了什么，然后让用户选择：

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

执行 Codex 只读检查（仓库存在时），检查 Git 中 codex/AGENTS.md 的本地修改与未推送状态。报告旧布局残留、skill live 位置，以及每个 item 的状态（相同 / 仓库更新 / 本地修改 / 冲突 / 待删除），不做任何写入。

## Git 失败处理

| 情形 | 告知用户 |
|------|----------|
| 非快进（本地与远端分叉） | 展示两侧 `git log --oneline -3`，让用户选择：重置到远端，或自行合并 |
| 未提交改动阻碍 pull | 展示改动，由用户决定提交还是丢弃 |
| 认证 / 网络错误 | 检查 SSH key、`git remote -v`、GitHub 权限 |

## 汇报格式

**Action** / **Result**（success / blocked）/ **Details**（迁移、commit 范围、各 item 状态、删除项、BLOCK 项及 diff 摘要）/ **Next step**（仅在被阻塞或有后续建议时）。

不提交密钥、`.env`、凭据；暂存前看过 `git status`。
