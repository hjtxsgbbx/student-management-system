# 来源说明

- 上游：https://github.com/anthropics/skills  →  `skills/frontend-design/`
- 抓取：raw.githubusercontent.com（main 分支），2026-11-18
- 许可：**Apache License 2.0**（见同目录 LICENSE.txt）
- 大小：SKILL.md 9,390 字节 / LICENSE.txt 10,174 字节

## 为什么收这一份

它是这类 skill 的**正源**。ECC 仓库里的 `frontend-design-direction` 明确写着：
"ECC intentionally does not rebundle the canonical Anthropic `frontend-design` skill.
Install that from `anthropics/skills` when you want the official upstream skill."

所以本地 `~/.agents/skills/frontend-design`（3,823 B，origin: ECC）**不是官方版**，此处收录官方原文。

## 更新方式

curl -sSL https://raw.githubusercontent.com/anthropics/skills/main/skills/frontend-design/SKILL.md \
  -o vendor/anthropic-frontend-design/SKILL.md
