---
name: jira-review
description: 汇总 Jira 工单并写入飞书多维表格。当用户说"汇总一下上周的jira""帮我把jira数据放到飞书"或给出飞书文档链接并要求汇总 Jira 时使用。
---

# Jira 汇总写入飞书（jira-review）

## 触发时机

- 用户提到：**"汇总一下上周的 jira"**（含飞书链接或默认目标表格）
- 用户提到：**"帮我把 xxxx-xx-xx～xxxx-xx-xx 的 jira 数据放到飞书"**
- 用户给出飞书文档链接并要求汇总 Jira 数据

## 第一步：确定时间范围

### 情况 A：用户说"上周"

用 Python 计算"上周一到今天（含）"：

```python
from datetime import date, timedelta
today = date.today()
# 上周一 = 本周一再往前推7天
last_monday = today - timedelta(days=today.weekday() + 7)
start_date = last_monday.strftime("%Y-%m-%d")   # 例: 2026-02-09
end_date   = today.strftime("%Y-%m-%d")          # 例: 2026-02-16（今天，含）
```

### 情况 B：用户明确说出日期范围

直接使用用户给出的日期，例如 `2026-02-09 ～ 2026-02-24`：

```
start_date = "2026-02-09"
end_date   = "2026-02-24"
```

> end_date 在 JQL 中使用 `<` 时需要 +1 天；使用 `<=` 时直接用 end_date。

## 第二步：构造 JQL 并调用脚本

### JQL 模板

```
project = ONLINE AND component in ("25-5.连接器打通")
AND createdDate >= "{start_date}" AND createdDate < "{end_date_plus_one}"
ORDER BY created ASC, cf[10402] ASC, key ASC
```

### 调用命令（写入飞书模式）

```bash
python ~/.cursor/skills/jira-review/scripts/jira_jql_query.py \
  --jql '...' \
  --max-results 100 \
  --feishu \
  --feishu-url 'https://qima.feishu.cn/wiki/AlEPw1gAViu2ibk24rJcN6fIn3b?table=tblYzrohNE3llKLH&view=vew3MXlMwL'
```

- `--feishu-url`：飞书文档链接（脚本自动解析 app_token 和 table_id）
- 飞书凭证通过环境变量提供（二选一）：

```bash
# 推荐：通过 app_id + app_secret 自动换取 token
export FEISHU_APP_ID=cli_xxxxxxxxxxxxxxxxx
export FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx

# 或：直接使用已有 token（优先级更高）
export FEISHU_ACCESS_TOKEN=t-xxxxxxxxxxxxxxxxxxxxxxxx
```

### 认证变量汇总

| 场景 | 变量（二选一组） |
|------|------|
| Jira | `JIRA_BASE64_AUTH` 或 `JIRA_USER` + `JIRA_API_TOKEN` |
| 飞书（推荐）| `FEISHU_APP_ID` + `FEISHU_APP_SECRET` |
| 飞书（备用）| `FEISHU_ACCESS_TOKEN` |

## 第三步：脚本执行流程

1. JQL 搜索拿到 key 列表
2. 逐条 GET `/rest/api/2/issue/{key}` 获取详情
3. 提取所有字段（见字段映射表）
4. 对每条记录，**跳过空值字段**，调用飞书 API 写入
5. 输出写入成功的 key 数组（JSON）

### 字段映射表（Jira → 飞书多维表格）

| 飞书列名 | Jira 字段路径 |
|---------|--------------|
| `jira号` | `key` |
| `jira描述1` | `fields.summary` |
| `未命名` | `fields.status.statusCategory.id`（**int**） |
| `未命名1` | `fields.status.id`（**int**） |
| `未命名2` | `fields.customfield_13700.value` |
| `未命名3` | `fields.customfield_12803`（直接字符串） |
| `未命名4` | `fields.components[].name`（`;` 连接） |
| `未命名5` | `fields.components[].id`（单个时为 **int**，多个时 `;` 连接字符串） |
| `未命名7` / `线上问题分类` | `fields.customfield_13221.value` |
| `未命名8` | `fields.customfield_13221.child.value` |
| `未命名9` | `fields.reporter.name` |
| `未命名10` | `fields.assignee.name` |
| `jira创建时间` | `fields.created` |
| `未命名11` | `fields.issuetype.name` |
| `商家名称1` | `fields.customfield_10401` |
| `商家店铺ID` / `kdtid` | `fields.customfield_10402` |
| `JIRA解决时间2` | `fields.resolutiondate` |
| 未命名6/14/15/16/17、字段1/2/3、父记录、kdtid_old | 空，**不写入** |

## 第四步：最终输出给用户

脚本返回写入成功的 key 列表，Agent 告知用户：

> 已将 N 条工单写入飞书多维表格，key 列表：[ONLINE-XXXXXX, ...]
