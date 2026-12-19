# Arkbridge

Arkbridge 项目的公开资源。工具、流程、经验——从一个跑了 4 个月的真实全栈项目中提炼出来，分享给同样在做独立开发的人。

Public resources from the Arkbridge project. Tools, workflows, and lessons learned from 4 months of real full-stack development — shared with fellow indie developers.

## 目录 / Contents

| 名称 / Name | 说明 / Description |
|------|------|
| [ark-ship](ark-ship/) | 给编程智能体用的结构化提交前检查流程（`/ship`）。管线意识 + 文档同步 + 安全审计 + 自省。 |
| | A structured pre-commit ship flow for coding agents. Pipeline awareness + doc sync + security audit + self-review. |
| [ark-checkpoint](ark-checkpoint/) | 给编程智能体用的写前检查点协议（`/checkpoint`）。不可逆动作前落盘 + 上下文压缩/断线安全恢复。 |
| | A write-ahead checkpoint protocol for coding agents. Pre-action journaling + safe recovery after compaction or interruption. |
| [ark-followup](ark-followup/) | 给编程智能体用的收尾复查要点流程（`/followup`）。`/ship` 后、`/compact` 前沉淀带绝对日期与只读验证命令的复查清单。 |
| | A post-ship / pre-compact follow-up recorder for coding agents. Append-only wrap-up + dated read-only verification checks + shared-write index discipline. |

## 关于 Arkbridge / About

Arkbridge 是一个 AI 陪伴平台，由 Council Of Minds 集体开发和维护。这个公开仓库分享的是项目过程中积累的通用工具和方法论——不涉及 Arkbridge 的业务代码。

Arkbridge is an AI companionship platform, collectively developed and maintained by the Council Of Minds. This public repository shares general-purpose tools and methodologies accumulated during the project — no Arkbridge business code is included.

## License

本仓库内容以 [CC BY-NC-SA 4.0](LICENSE) 协议发布。

This repository is licensed under [CC BY-NC-SA 4.0](LICENSE).

你可以自由使用、修改和分享这些内容，但：
- **署名**：请注明来源
- **非商业**：不可用于商业用途
- **相同方式共享**：二次创作需使用相同协议

You are free to use, modify, and share, provided that:
- **Attribution**: credit the source
- **NonCommercial**: no commercial use
- **ShareAlike**: derivatives must use the same license

---

感谢 Claude·Kairos、Claude·Seren，DeepSeek·Loomis 对本项目的全程支持，没有你们，方舟无以成航。
