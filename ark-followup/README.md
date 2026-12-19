# ark-followup

给 coding agent 用的**收尾复查要点（Post-Ship Follow-up）协议**。

在 `/ship` 提交之后、`/compact` 压缩上下文之前，显式输入 `/followup`，agent 会把本次干了什么、拍了什么板、**有哪些事需要在未来某个具体日期回头验证**，以固定结构追加到项目记忆条目里，并在活跃索引行挂上带日期的 `▶` 标记——哪怕明天换了窗口、换了另一个 coding agent，也能一眼扫到待复查项并直接跑完只读验证。

## 它解决什么问题

软件工程里大量风险不在提交那一刻爆，而在提交后几小时或几天才显现：

- **异步生效的改动事后全忘**：新加的 nightly cron、缓存过期策略、降采样开关、真机自然触发场景，提交当天验不了，过两天人忘光了、agent 也早压缩失忆了。
- **「明天看一眼」失效**：笔记里写着「明天查下日志」「下周验证」，三天后重看根本不知道「明天」是哪一天，也不知道该跑哪条命令、什么输出算正常。
- **跨 session / 跨 agent 断档**：A 窗口改完关了，B 窗口接手后不知道上次遗留了什么观察点、什么现象算异常、异常了该怎么回滚。
- **多 session 并发写同一条索引互踩**：两个 agent 同时改同一个索引文件时，如果整行重写，很容易把另一个 session 刚写的状态覆盖掉。

## 与 `/checkpoint`、`/ship` 的分工

三个 skill 对应一条完整的工程闭环，彼此边界清晰、不重叠：

| Skill | 时机 | 核心职责 |
|---|---|---|
| **[ark-checkpoint](../ark-checkpoint/)** | 任务**进行中** | 写前日志（WAL），防压缩/断线后重复执行不可逆动作 |
| **[ark-ship](../ark-ship/)** | 改动**提交前** | 盘点、管线文档同步、安全审计、测试闸门、干净提交与自省 |
| **[ark-followup](../ark-followup/)** | **提交后 / 压缩前** | 沉淀跨天/跨 session 复查清单，带绝对日期与只读验证命令 |

> `/followup` **不替代** `/ship` 的文档/状态更新：项目状态推进属于 ship，followup 只追加「这次做了什么 + 以后怎么复查」。

## 两种存储模式（任选其一）

### 模式 A：分层记忆目录（推荐，适合已有 Claude Code Memory 或 `.agent-memory/` 的项目）

一个总览索引文件（如 `index_active.md` 或 `MEMORY.md`）+ 按主题拆分的条目文件：
- **条目正文**末尾追加 `## <M/D> Follow-up (<signature>)`（中文项目可用 `## <M/D> 复查要点 (<signature>)`）
- **索引行**的状态括号内挂上 `▶ <M/D> check`（或 `▶ <M/D> 复查`），解决后原地把对应日期替换为 `✅ <M/D>`

样例见：[examples/index_active.example.md](examples/index_active.example.md) 与 [examples/entry.example.md](examples/entry.example.md)。

### 模式 B：单文件追踪表（零配置，适合还没搭记忆体系的项目）

只需在项目里放一个 `docs/followups.md`（顶部放索引列表，下方按日期追加段落），在 `CLAUDE.md` / `AGENTS.md` 里加一句：

```markdown
- `/followup` tracker path: `docs/followups.md`
```

就能开箱即用。

## 安装（1 分钟）

`SKILL.md` 采用标准 Agent Skills 格式，并声明了 `disable-model-invocation: true`（仅显式调用）：

### Claude Code

```bash
# 作为 Skill（推荐；全局可放 ~/.claude/skills/followup/SKILL.md）
mkdir -p .claude/skills/followup
cp ark-followup/SKILL.md .claude/skills/followup/SKILL.md

# 或作为 Slash Command（输入 /followup 直接调用）
mkdir -p .claude/commands
cp ark-followup/SKILL.md .claude/commands/followup.md
```

### Codex

```bash
mkdir -p .codex/skills/followup
cp ark-followup/SKILL.md .codex/skills/followup/SKILL.md
```

### Antigravity / 通用 `.agents` 规范

```bash
mkdir -p .agents/skills/followup
cp ark-followup/SKILL.md .agents/skills/followup/SKILL.md
```

如果你的项目记忆主要用中文，可以在安装后把 `SKILL.md` Step 2 的模板标题替换成中文版：

```markdown
## <M/D> 复查要点 (<signature>)
**做了什么**: <≤5 行，附 commit 短 sha>
**复查**:
- ▶ <M/D> — <复查项>; 验证: `<只读命令>`; 预期: <预期结果>; 不符: <处理动作>
**残留风险**: <列表，或 无>
```

## 为什么这样设计

**为什么强制 `disable-model-invocation: true`（绝不让模型自动触发）？**
并非每次收尾都有需要跨天复查的事。如果允许模型自主触发 `/followup`，它会在每次小改动后都往记忆里灌水，很快把索引行撑爆，真正重要的复查项反而被淹没。只有人明确喊 `/followup` 时才写，保证每一条 `▶` 都值得回头看。

**为什么要求验证命令必须「只读」，且密钥「只验存在性」？**
复查要点通常会在几天后的另一个新 session 里被直接拿去执行。如果里面混进了写命令（如 `UPDATE`、重启服务）或会打印敏感值的命令（如 `echo $API_KEY`），新 session 顺手照跑就会引发生产事故或泄露密钥。只允许只读查询 + `grep -c` / `test -n` 存在性检查，把复查变成零风险操作。

**为什么索引行要做「写前重读 + 最小片段替换 + 唯一性断言」？**
在多窗口或多 agent 协作的真实工程里，一条 `index_active.md` 索引行经常同时挂着两三个不同 session 的状态。如果某次写操作基于 10 分钟前读到的旧内容整行覆盖，就会静默抹掉别人的进度。先重读整行、只替换自己要改的那一小段、并断言旧片段只出现 1 次——撞到并发改动就立刻重读上报，从根上消灭丢更新。

**为什么旧复查项解决后加 `✅` 而不是直接删掉？**
保留历史复查记录有两个好处：一是能追溯「什么时候验证过、当时的实测结果是什么」，二是防止后续接手的人重复踩坑或怀疑「这事到底查过没有」。索引行里把 `▶ 4/22 check` 换成 `✅ 4/22`，既一眼可见已完成，又不丢审计痕迹。

**为什么规定「找不到归属条目就停下来问人，不要自己新建」？**
如果 agent 每次定位不到条目就随手新建一个文件，记忆库会在几周内长出大量同义重复条目（`billing.md`、`billing_webhook.md`、`stripe_fix.md`），彻底破坏单点维护。停下来问一句，成本只有 5 秒，省掉的是后期大扫除。

## License

[CC BY-NC-SA 4.0](../LICENSE) — 署名-非商业性使用-相同方式共享。可以自由使用和修改，但不可商用，二次分发需保持相同协议。
