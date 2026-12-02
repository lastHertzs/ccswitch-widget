#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据源：只读查询 cc-switch 的 SQLite 库，聚合当日用量。

唯一的平台无关数据入口——换平台/换数据源只需改这一层。

关键语义（input_token_semantics）：
  1 = Codex 系，input_tokens 已包含 cache_read，未缓存输入 = input - cache_read
  2 = DSH/WorkBuddy 系，input_tokens 即未缓存部分
命中率 = cache_read / (未缓存输入 + cache_read)
"""

import sqlite3
from datetime import date, datetime, time as dtime
from pathlib import Path

SOURCE_LABELS = {
    "codex_session": "Codex",
    "dsh_session": "DSH",
    "workbuddy_session": "WorkBuddy",
    "claude_session": "Claude",
    "proxy": "Proxy",
}


def _query(con, start, end, today):
    """优先查原始请求日志；当日无记录时退回日汇总表。"""
    rows = con.execute(
        """
        SELECT model, data_source, input_tokens, output_tokens,
               cache_read_tokens, cache_creation_tokens,
               total_cost_usd, input_token_semantics
          FROM proxy_request_logs
         WHERE created_at >= ? AND created_at < ?
        """,
        (start, end),
    ).fetchall()
    source = "proxy_request_logs"
    if not rows:
        rows = con.execute(
            """
            SELECT model, app_type AS data_source, input_tokens, output_tokens,
                   cache_read_tokens, cache_creation_tokens,
                   total_cost_usd, input_token_semantics
              FROM usage_daily_rollups
             WHERE date = ?
            """,
            (today.isoformat(),),
        ).fetchall()
        source = "usage_daily_rollups"
    return rows, source


def fetch_usage(db_path):
    """读取本地当日的 cc-switch 用量，按 模型 + 来源 聚合。

    以只读 URI 打开，避免挂件锁库影响 cc-switch 自身写入。
    """
    today = date.today()
    start = int(datetime.combine(today, dtime.min).timestamp())
    end = start + 86_400

    uri = Path(db_path).as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=4)
    con.row_factory = sqlite3.Row
    try:
        rows, source = _query(con, start, end, today)
    finally:
        con.close()

    groups = {}
    for r in rows:
        key = (r["model"] or "unknown", r["data_source"] or "unknown")
        g = groups.setdefault(
            key,
            dict(
                model=key[0], source=key[1], requests=0, cost=0.0,
                input=0, output=0, cache=0, hit_tokens=0, prompt_tokens=0, total=0,
            ),
        )
        inp = int(r["input_tokens"] or 0)
        out = int(r["output_tokens"] or 0)
        cache_read = int(r["cache_read_tokens"] or 0)
        cache_create = int(r["cache_creation_tokens"] or 0)
        sem = int(r["input_token_semantics"] or 0)

        # semantics=1: input_tokens 已包含 cache_read；其余语义：input_tokens 为未缓存部分
        uncached = max(inp - cache_read, 0) if sem == 1 else inp
        prompt = uncached + cache_read + cache_create
        hit_base = uncached + cache_read

        g["requests"] += 1
        g["cost"] += float(r["total_cost_usd"] or 0)
        g["input"] += uncached
        g["output"] += out
        g["cache"] += cache_read + cache_create
        g["hit_tokens"] += cache_read
        g["prompt_tokens"] += hit_base
        g["total"] += prompt + out

    models = sorted(groups.values(), key=lambda x: x["cost"], reverse=True)
    total = dict(
        cost=sum(m["cost"] for m in models),
        input=sum(m["input"] for m in models),
        output=sum(m["output"] for m in models),
        cache=sum(m["cache"] for m in models),
        total=sum(m["total"] for m in models),
        hit_tokens=sum(m["hit_tokens"] for m in models),
        prompt_tokens=sum(m["prompt_tokens"] for m in models),
        requests=sum(m["requests"] for m in models),
    )
    total["hit_rate"] = total["hit_tokens"] / total["prompt_tokens"] if total["prompt_tokens"] else 0.0
    for m in models:
        m["hit_rate"] = m["hit_tokens"] / m["prompt_tokens"] if m["prompt_tokens"] else 0.0
        m["source_label"] = SOURCE_LABELS.get(
            m["source"], m["source"].replace("_session", "").title())
    return dict(date=today.isoformat(), models=models, total=total, source=source)
