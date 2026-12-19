# ark-checkpoint

给 coding agent 用的**写前检查点（Write-Ahead Checkpoint）协议**。

长任务跑着跑着触发 `/compact`（上下文压缩）、网络断线、进程崩溃或者需要重启客户端时，聊天记录会丢细节，agent 很容易在恢复后猜错进度——把推过的代码再推一遍、把跑过的迁移再跑一遍，或者把别的 session 改的文件当成自己的。

`/checkpoint` 让 agent 为每个进行中的任务维护一份紧凑的、磁盘落盘的**写前状态单**：每做一步不可逆或外部动作之前先落盘「打算做什么、怎么验、能不能重试」，做完立刻用只读命令验证再清掉标记。哪怕在命令执行到一半时断掉，恢复后的新 session 也能靠证据判断真实现状，不盲目重跑。

## 它解决什么问题

长对话 / 跨窗口工程里最常见的 4 类翻车：

- **上下文压缩后重复执行副作用**：压缩摘要只写了「准备部署 / 准备 push」，恢复后的 agent 不知道到底执行过没有，顺手又跑了一遍。
- **中断后的二元幻觉**：命令中途断开时，agent 要么假设「肯定失败了」直接重跑（撞出重复写入/冲突），要么假设「肯定成功了」直接往下走（留下一堆半成品）。
- **多 session / 多工具互踩**：两个窗口同时改一个仓库，恢复后搞不清 `git status` 里哪些脏文件是自己改的、哪些是别人的。
- **恢复成本爆炸**：每次 `/compact` 之后要重读几十个文件、靠记忆拼凑上下文，还经常漏掉之前已经拍板的约束和非目标。

## 核心机制：Write-Ahead（写前日志）状态机

`/checkpoint` 借用了数据库的 WAL（Write-Ahead Logging）思想，但刻意保持极简：

```
  [日常改代码] ──▶ 阶段边界更新一次 Completed / Next safe action（不走 WAL）

  [不可逆 / 外部动作]（commit / push / 部署 / 重启服务 / DB 写入 / 耗时命令 / 等审批）
        │
        ▼
  1. 刷新实时 Git / 外部状态，写清唯一动作 + 预期结果 + 验证方法 + 重试安全性
  2. 标记 In-flight state: armed，更新时间
  3. 执行该动作
  4. 用只读命令验证真实状态
  5. 写下证据，清空 In flight，复位 In-flight state: none，写好下一步安全动作
```

**关键规则**：一旦恢复时发现 `In-flight state: armed` 或 `unknown`，协议强制 agent：
1. **禁止盲目重跑**记录里的动作；
2. 先用只读命令核验真实 Git / 远端 / 服务状态；
3. 拿到实证后，才把 `In-flight state` 复位为 `none` 并继续下一步。

## 与 `/ship`、`/followup` 的分工

这三个 skill 各管一段生命周期，可以单独用，也可以串联：

| Skill | 管哪一段 | 产出物 | 不碰什么 |
|---|---|---|---|
| **[ark-checkpoint](../ark-checkpoint/)** | 任务**进行中**的状态保全与断点恢复 | 每个任务一份临时检查点文件（不入库） | 不当延期提醒渠道，不替代实时 `git status` |
| **[ark-ship](../ark-ship/)** | 改动完成后的**提交前闸门** | 干净的 commit、文档同步、安全审计与自省 | 不管跨天的异步验证 |
| **[ark-followup](../ark-followup/)** | 交付之后、压缩之前的**延期复查沉淀** | 追加进项目记忆 / 复查表的带日期 `▶` 清单 | 不管任务中途的断点恢复 |

典型工作流：开工/多阶段任务中用 `/checkpoint` 护航 → 收尾提交走 `/ship` → 有需要过几天再验证的事就跑 `/followup` → 安心 `/compact`。

## 安装（1 分钟）

`SKILL.md` 采用通用的 Agent Skills 格式（标准 YAML frontmatter），可直接用于主流 coding agent：

### Claude Code

```bash
# 作为 Skill（推荐，项目级；全局可放到 ~/.claude/skills/checkpoint/SKILL.md）
mkdir -p .claude/skills/checkpoint
cp ark-checkpoint/SKILL.md .claude/skills/checkpoint/SKILL.md

# 或者作为 Slash Command（输入 /checkpoint 直接调用）
mkdir -p .claude/commands
cp ark-checkpoint/SKILL.md .claude/commands/checkpoint.md
```

### Codex

```bash
# 项目级或全局（~/.codex/skills/checkpoint/SKILL.md）
mkdir -p .codex/skills/checkpoint
cp ark-checkpoint/SKILL.md .codex/skills/checkpoint/SKILL.md
```

### Antigravity / 通用 `.agents` 规范

```bash
# 项目级（全局可放到 ~/.gemini/config/skills/checkpoint/SKILL.md 或 ~/.agents/skills/checkpoint/SKILL.md）
mkdir -p .agents/skills/checkpoint
cp ark-checkpoint/SKILL.md .agents/skills/checkpoint/SKILL.md
```

### 建议配套：把检查点目录加入 `.gitignore`

检查点是工作过程中的恢复文件，不应该混进业务代码提交：

```bash
echo ".checkpoints/" >> .gitignore
```

如果你习惯把多个项目的检查点集中放到一个固定的本地目录（例如 `~/dev-checkpoints/<client>/`），只需在你的项目 `CLAUDE.md` / `AGENTS.md` 或 `SKILL.md` 的 `Location` 一节改掉默认路径即可。

## 示例

完整填写样例见 [examples/checkpoint.example.md](examples/checkpoint.example.md)。

## 为什么这样设计

**为什么普通改代码不走 `armed` 周期？**
如果每编辑一行代码都先写一次检查点再改文件再清检查点，开销太大，agent 和人很快就会嫌烦而放弃。工作区里的本地编辑随时可以通过 `git diff` 看到全貌，只在阶段边界记一次就够了；真正危险的是离开工作区的不可逆/外部副作用（push、部署、改库、重启容器、等长命令）。

**为什么每次 `In flight` 只允许写一个动作？**
如果一次写三条动作（"提交 + 推送 + 重启服务"），中途断掉后你得排查 3 个动作的 8 种部分成功组合。一次只 arm 一个动作，恢复时的验证面永远收敛到单一问题：「这一步到底发生了没有？」

**为什么多客户端要分目录？**
如果你同时用 Claude Code、Codex、Antigravity 或 Cursor 在同一台机器上干活，把检查点按 `.checkpoints/<client>/` 分开，可以避免两个 agent 互相覆盖对方正在 `armed` 的检查点文件。

**为什么强调「检查点不是提醒渠道」？**
检查点服务的是「当前任务断掉后立刻接续」。一旦任务标了 `Status: complete`，就很少再有人回头翻旧检查点。那些「3 天后看下 cron 有没有正常跑」的事，如果埋在已完结的检查点里，大概率石沉大海——这类事应该交给 [ark-followup](../ark-followup/) 落到带日期索引的复查清单里。

**为什么严禁写入密钥、环境变量和整段日志？**
检查点是纯文本 Markdown，经常会被 agent 整份读回上下文，也可能被误扫或留在本地磁盘上。只记「已验证某配置非空（`test -n`）」「某测试 42/42 通过」这类最小证据，不抄值、不贴日志墙。

## License

[CC BY-NC-SA 4.0](../LICENSE) — 署名-非商业性使用-相同方式共享。可以自由使用和修改，但不可商用，二次分发需保持相同协议。
