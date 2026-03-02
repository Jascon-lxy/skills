#!/usr/bin/env python3
"""
通过 JQL 查询 Jira 数据，逐条拉取详情后写入飞书多维表格，供 Agent 调用。

认证（环境变量）：
  Jira  : JIRA_BASE64_AUTH  或  JIRA_USER + JIRA_API_TOKEN
  飞书  : FEISHU_APP_ID + FEISHU_APP_SECRET（推荐，自动换取 token）
          或  FEISHU_ACCESS_TOKEN（直接传 token）

常用示例：
  # 仅打印 JQL 搜索结果（JSON）
  python jira_jql_query.py --jql 'project = ONLINE AND created >= "2026-02-09"'

  # 拉取详情并写入飞书（通过 app_id + app_secret 自动获取 token）
  export JIRA_BASE64_AUTH=xxxxx
  export FEISHU_APP_ID=cli_xxxxxxxxxx
  export FEISHU_APP_SECRET=xxxxxxxxxxxxxxxx
  python jira_jql_query.py \\
    --jql 'project = ONLINE AND component in ("25-5.连接器打通") AND createdDate >= "2026-02-09" AND createdDate < "2026-02-24"' \\
    --feishu \\
    --feishu-url 'https://qima.feishu.cn/wiki/AlEPw1gAViu2ibk24rJcN6fIn3b?table=tblYzrohNE3llKLH&view=vew3MXlMwL'
"""

import argparse
import base64
import json
import os
import sys
import time
from urllib.parse import urlparse, parse_qs

try:
    import requests
except ImportError:
    print("请先安装: pip install requests", file=sys.stderr)
    sys.exit(1)

JIRA_BASE_URL = os.environ.get("JIRA_BASE_URL", "https://jira.qima-inc.com")
JIRA_SEARCH_PATH = "/rest/api/2/search"
JIRA_ISSUE_PATH = "/rest/api/2/issue/{key}"

FEISHU_RECORD_API = "https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records"
FEISHU_TOKEN_API = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"

DEFAULT_SEARCH_FIELDS = [
    "summary",
    "status",
    "created",
    "assignee",
    "customfield_10402",
]


# ---------- 认证 ----------

def get_jira_auth() -> str | None:
    base64_auth = os.environ.get("JIRA_BASE64_AUTH")
    if base64_auth:
        return f"Basic {base64_auth.strip()}"
    user = os.environ.get("JIRA_USER")
    token = os.environ.get("JIRA_API_TOKEN")
    if user and token:
        encoded = base64.b64encode(f"{user}:{token}".encode()).decode()
        return f"Basic {encoded}"
    return None


def fetch_feishu_token(app_id: str, app_secret: str) -> str:
    """
    通过飞书 app_id + app_secret 调用接口获取 tenant_access_token。

    POST https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal
    """
    resp = requests.post(
        FEISHU_TOKEN_API,
        headers={"Content-Type": "application/json"},
        json={"app_id": app_id, "app_secret": app_secret},
        timeout=15,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("code") != 0:
        raise ValueError(f"获取飞书 token 失败: code={result.get('code')}, msg={result.get('msg')}")
    return result["tenant_access_token"]


def resolve_feishu_token(
    app_id: str = None,
    app_secret: str = None,
    access_token: str = None,
) -> str:
    """
    按优先级解析飞书 token：
      1. 直接传入的 access_token（或环境变量 FEISHU_ACCESS_TOKEN）
      2. app_id + app_secret（或环境变量 FEISHU_APP_ID + FEISHU_APP_SECRET）自动换取
    """
    token = access_token or os.environ.get("FEISHU_ACCESS_TOKEN", "").strip()
    if token:
        return token

    aid = app_id or os.environ.get("FEISHU_APP_ID", "").strip()
    asecret = app_secret or os.environ.get("FEISHU_APP_SECRET", "").strip()
    if aid and asecret:
        return fetch_feishu_token(aid, asecret)

    raise ValueError(
        "未配置飞书凭证。请设置以下任一组环境变量：\n"
        "  FEISHU_APP_ID + FEISHU_APP_SECRET（推荐）\n"
        "  FEISHU_ACCESS_TOKEN（直接 token）"
    )


# ---------- 飞书 URL 解析 ----------

def parse_feishu_url(url: str) -> tuple[str, str]:
    """
    解析飞书多维表格链接，返回 (app_token, table_id)。

    支持格式：
      https://qima.feishu.cn/wiki/{app_token}?table={table_id}&view=...
      https://qima.feishu.cn/base/{app_token}?table={table_id}&view=...
    """
    parsed = urlparse(url)
    # app_token 在 path 最后一段
    app_token = parsed.path.rstrip("/").split("/")[-1]
    qs = parse_qs(parsed.query)
    table_ids = qs.get("table", [])
    if not table_ids:
        raise ValueError(f"无法从 URL 解析 table_id，请确认链接格式: {url}")
    return app_token, table_ids[0]


# ---------- Jira API ----------

def jira_jql_search(
    jql: str,
    base_url: str = None,
    max_results: int = 100,
    start_at: int = 0,
    fields: list = None,
    auth_header: str = None,
) -> dict:
    """POST /rest/api/2/search，返回 Jira 搜索结果 JSON。"""
    base_url = (base_url or JIRA_BASE_URL).rstrip("/")
    auth = auth_header or get_jira_auth()
    if not auth:
        raise ValueError("未配置 Jira 认证。请设置 JIRA_BASE64_AUTH 或 JIRA_USER + JIRA_API_TOKEN")

    payload = {
        "jql": jql,
        "maxResults": max_results,
        "startAt": start_at,
        "fields": fields if fields is not None else DEFAULT_SEARCH_FIELDS,
    }
    resp = requests.post(
        f"{base_url}{JIRA_SEARCH_PATH}",
        headers={"Content-Type": "application/json", "Authorization": auth},
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def jira_get_issue(key: str, base_url: str = None, auth_header: str = None) -> dict:
    """GET /rest/api/2/issue/{key}，返回单个 Issue 详情 JSON。"""
    base_url = (base_url or JIRA_BASE_URL).rstrip("/")
    auth = auth_header or get_jira_auth()
    if not auth:
        raise ValueError("未配置 Jira 认证。请设置 JIRA_BASE64_AUTH 或 JIRA_USER + JIRA_API_TOKEN")

    resp = requests.get(
        f"{base_url}{JIRA_ISSUE_PATH.format(key=key)}",
        headers={"Authorization": auth},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


# ---------- 字段提取 ----------

def _safe(obj, *keys, default=""):
    """多级安全取值，任一层为 None 返回 default。"""
    for k in keys:
        if obj is None:
            return default
        if isinstance(obj, list):
            try:
                obj = obj[int(k)]
            except (IndexError, ValueError, TypeError):
                return default
        elif isinstance(obj, dict):
            obj = obj.get(k)
        else:
            return default
    return obj if obj is not None else default


def extract_feishu_fields(issue_detail: dict) -> dict:
    """
    从 GET /rest/api/2/issue/{key} 的返回中提取飞书字段。
    空值字段自动跳过（不写入返回字典）。
    """
    f = issue_detail.get("fields") or {}
    key = issue_detail.get("key", "")

    components = f.get("components") or []
    comp_names = ";".join(c.get("name", "") for c in components)
    # 飞书期望数字类型；多个 component 时取第一个 id，单个时直接取
    comp_id_raw = components[0].get("id", "") if len(components) == 1 else ";".join(c.get("id", "") for c in components)

    kdt_id = str(_safe(f, "customfield_10402")).strip()

    def _int_or_none(val):
        """尝试转为 int，失败则返回 None（由空值过滤逻辑丢弃）。"""
        try:
            return int(val)
        except (TypeError, ValueError):
            return None

    def _comp_id_val():
        """components.id：单个时返回 int，多个时返回分号字符串。"""
        if len(components) == 1:
            return _int_or_none(components[0].get("id", ""))
        joined = ";".join(c.get("id", "") for c in components)
        return joined if joined else None

    candidates = {
        "jira号": key,
        "jira描述1": str(_safe(f, "summary")),
        "未命名": _int_or_none(_safe(f, "status", "statusCategory", "id")),   # int
        "未命名1": _int_or_none(_safe(f, "status", "id")),                     # int
        "未命名2": str(_safe(f, "customfield_13700", "value")),
        "未命名3": str(_safe(f, "customfield_12803")),
        "未命名4": comp_names,
        "未命名5": _comp_id_val(),                                              # int 或 str
        "未命名7": str(_safe(f, "customfield_13221", "value")),
        "未命名8": str(_safe(f, "customfield_13221", "child", "value")),
        "未命名9": str(_safe(f, "reporter", "name")),
        "未命名10": str(_safe(f, "assignee", "name")),
        "jira创建时间": str(_safe(f, "created")),
        "未命名11": str(_safe(f, "issuetype", "name")),
        "商家名称1": str(_safe(f, "customfield_10401")),
        "商家店铺ID": kdt_id,
        "线上问题分类": str(_safe(f, "customfield_13221", "value")),
        "JIRA解决时间2": str(_safe(f, "resolutiondate")),                       # 大写 JIRA
        "kdtid": kdt_id,
    }
    # 跳过空值（None、空字符串、字符串"None"）
    return {k: v for k, v in candidates.items() if v is not None and v != "" and v != "None"}


# ---------- 飞书写入 ----------

def feishu_write_record(
    app_token: str,
    table_id: str,
    fields: dict,
    access_token: str,
) -> tuple[bool, int, str]:
    """
    向飞书多维表格写入单条记录。

    :return: (success, code, msg)
    """
    url = FEISHU_RECORD_API.format(app_token=app_token, table_id=table_id)
    resp = requests.post(
        url,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {access_token}",
        },
        json={"fields": fields},
        timeout=30,
    )
    resp.raise_for_status()
    result = resp.json()
    code = result.get("code", -1)
    msg = result.get("msg", "")
    return code == 0, code, msg


# ---------- 主流程 ----------

def export_to_feishu(
    jql: str,
    feishu_url: str,
    base_url: str = None,
    max_results: int = 100,
    start_at: int = 0,
    delay: float = 0.2,
    jira_auth: str = None,
    feishu_app_id: str = None,
    feishu_app_secret: str = None,
    feishu_token: str = None,
) -> list[str]:
    """
    1. JQL 搜索拿 key 列表
    2. 逐条 GET 详情
    3. 提取字段（空值跳过）
    4. 写入飞书多维表格

    飞书认证优先级：feishu_token > FEISHU_ACCESS_TOKEN 环境变量
                    > feishu_app_id+feishu_app_secret > FEISHU_APP_ID+FEISHU_APP_SECRET 环境变量

    :return: 成功写入的 key 列表
    """
    app_token, table_id = parse_feishu_url(feishu_url)
    jira_auth = jira_auth or get_jira_auth()

    if not jira_auth:
        raise ValueError("未配置 Jira 认证。请设置 JIRA_BASE64_AUTH 或 JIRA_USER + JIRA_API_TOKEN")

    print("[0/3] 获取飞书访问凭证...", file=sys.stderr)
    resolved_token = resolve_feishu_token(
        app_id=feishu_app_id,
        app_secret=feishu_app_secret,
        access_token=feishu_token,
    )
    print("[0/3] 飞书 token 获取成功", file=sys.stderr)

    print(f"[1/3] 执行 JQL 查询...", file=sys.stderr)
    search_result = jira_jql_search(
        jql=jql,
        base_url=base_url,
        max_results=max_results,
        start_at=start_at,
        fields=["summary"],
        auth_header=jira_auth,
    )
    issues = search_result.get("issues") or []
    total = search_result.get("total", len(issues))
    print(f"[1/3] 共 {total} 条，本次处理 {len(issues)} 条", file=sys.stderr)

    if not issues:
        print("未找到任何工单。", file=sys.stderr)
        return []

    keys = [issue["key"] for issue in issues]

    print(f"[2/3] 逐条拉取详情并写入飞书（app={app_token}, table={table_id}）...", file=sys.stderr)
    success_keys: list[str] = []

    for idx, key in enumerate(keys, 1):
        print(f"      {idx}/{len(keys)} {key}", file=sys.stderr, end="\r")
        try:
            detail = jira_get_issue(key=key, base_url=base_url, auth_header=jira_auth)
            fields = extract_feishu_fields(detail)
            ok, code, msg = feishu_write_record(
                app_token=app_token,
                table_id=table_id,
                fields=fields,
                access_token=resolved_token,
            )
            if ok:
                success_keys.append(key)
            else:
                print(f"\n      [警告] {key} 写入失败 code={code} msg={msg}", file=sys.stderr)
                print(f"             fields={json.dumps(fields, ensure_ascii=False)}", file=sys.stderr)
        except requests.RequestException as e:
            print(f"\n      [错误] {key}: {e}", file=sys.stderr)
        if delay > 0:
            time.sleep(delay)

    print("", file=sys.stderr)
    print(f"[3/3] 完成，成功写入 {len(success_keys)}/{len(keys)} 条", file=sys.stderr)
    return success_keys


# ---------- CLI ----------

def main():
    parser = argparse.ArgumentParser(
        description="通过 JQL 查询 Jira 并写入飞书多维表格（供 Agent 调用）"
    )
    parser.add_argument("--jql", required=True, help="JQL 查询字符串")
    parser.add_argument("--max-results", type=int, default=100, help="单次最大返回条数，默认 100")
    parser.add_argument("--start-at", type=int, default=0, help="分页起始下标，默认 0")
    parser.add_argument("--base-url", default=None, help="Jira 基础 URL（可覆盖环境变量）")
    parser.add_argument("--delay", type=float, default=0.2, help="每次请求间隔秒数，默认 0.2")

    # 飞书模式
    parser.add_argument("--feishu", action="store_true", help="启用飞书写入模式")
    parser.add_argument(
        "--feishu-url", default=None,
        help="飞书多维表格链接，例如: https://qima.feishu.cn/wiki/xxx?table=tblxxx",
    )
    parser.add_argument(
        "--feishu-app-id", default=None,
        help="飞书应用 app_id（可覆盖环境变量 FEISHU_APP_ID），与 --feishu-app-secret 一起使用自动换取 token",
    )
    parser.add_argument(
        "--feishu-app-secret", default=None,
        help="飞书应用 app_secret（可覆盖环境变量 FEISHU_APP_SECRET）",
    )
    parser.add_argument(
        "--feishu-token", default=None,
        help="飞书 tenant_access_token（直接传入，优先级高于 app_id/app_secret）",
    )

    # 纯 JSON 模式
    parser.add_argument("--output", choices=["json", "pretty"], default="json",
                        help="JSON 模式输出格式（--feishu 时忽略）")
    parser.add_argument("--fields", nargs="+", default=None,
                        help="（仅 JSON 模式）返回字段列表")

    args = parser.parse_args()

    if args.feishu:
        if not args.feishu_url:
            print("--feishu 模式必须同时传 --feishu-url", file=sys.stderr)
            sys.exit(1)
        try:
            success_keys = export_to_feishu(
                jql=args.jql,
                feishu_url=args.feishu_url,
                base_url=args.base_url,
                max_results=args.max_results,
                start_at=args.start_at,
                delay=args.delay,
                feishu_app_id=args.feishu_app_id,
                feishu_app_secret=args.feishu_app_secret,
                feishu_token=args.feishu_token,
            )
        except ValueError as e:
            print(str(e), file=sys.stderr)
            sys.exit(2)
        except requests.RequestException as e:
            print(f"请求失败: {e}", file=sys.stderr)
            if hasattr(e, "response") and e.response is not None:
                print(e.response.text, file=sys.stderr)
            sys.exit(3)
        # 输出成功 key 数组（供 Agent 读取）
        print(json.dumps(success_keys, ensure_ascii=False))
        return

    # 普通 JSON 模式
    try:
        data = jira_jql_search(
            jql=args.jql,
            base_url=args.base_url,
            max_results=args.max_results,
            start_at=args.start_at,
            fields=args.fields,
        )
    except ValueError as e:
        print(str(e), file=sys.stderr)
        sys.exit(2)
    except requests.RequestException as e:
        print(f"请求失败: {e}", file=sys.stderr)
        if hasattr(e, "response") and e.response is not None:
            print(e.response.text, file=sys.stderr)
        sys.exit(3)

    if args.output == "pretty":
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(data, ensure_ascii=False))


if __name__ == "__main__":
    main()
