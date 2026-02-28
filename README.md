# Cursor Skills

本仓库用于存放 [Cursor](https://cursor.com) 的 **Agent Skills**，供 AI 助手在对话中按场景自动加载并执行专项能力。

## 什么是 Skill？

Skill 是一份带 YAML 头部的 Markdown 文件（`SKILL.md`），用于定义：

- **何时启用**：名称、描述与触发场景
- **如何执行**：角色设定、流程步骤与输出格式

当用户表达与某 Skill 描述匹配的意图时，Agent 会读取对应 `SKILL.md` 并按其中规范完成任务。

## 当前 Skills

| Skill | 说明 |
|-------|------|
| [java-code-cr](./java-code-cr/) | 对指定 diff/PR 进行 **Java 代码审查**，覆盖正确性、并发、安全、性能与可维护性；适用于「帮我给 xx cr 一下」等场景。 |

## 使用方式

- 将本仓库克隆或链接到 Cursor 的 skills 目录（如 `~/.cursor/skills`），或确保 Cursor 已配置指向本仓库的 skills 路径。
- 在 Cursor 对话中直接说出与某 Skill 描述相符的请求（例如：「帮我给这个 Java diff cr 一下」），Agent 会自动选用对应 Skill 并按要求执行。

## 目录结构

```
skills/
├── README.md           # 本文件
└── java-code-cr/       # Java 代码 CR Skill
    ├── SKILL.md        # Skill 定义（名称、描述、流程、输出格式）
    └── STANDARDS.md    # 审查原则与规范（被 SKILL 引用）
```

## 添加新 Skill

每个 Skill 建议单独建目录，目录内至少包含一个 `SKILL.md`。如需统一规范或依赖文档，可像 `java-code-cr` 一样增加 `STANDARDS.md` 等文件，并在 `SKILL.md` 中说明先读这些文件再执行。

---

*本仓库为 Cursor Agent Skills 集合，随需求可继续扩展更多专项 Skill。*
