"""Local, read-only stdio MCP endpoint for ChatGPT Secure MCP Tunnel."""
import asyncio
import ctypes
import datetime
import json
import math
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SDK = ROOT / "stockdb" / "pybao"
sys.path.insert(0, str(SDK))
# Explicit absolute loading also works around LoadLibraryEx failures on this host.
if os.name == "nt":
    _native_library = ctypes.WinDLL(str(SDK / "stockdb.pyd"))
from stock_sdk import init, rd, zb, bk
from native_mcp import NativeMCP

init("127.0.0.1", 7899, warm=False)
mcp = NativeMCP("Local StockDB Research")


def json_result(value):
    def clean(item):
        if isinstance(item, float) and not math.isfinite(item):
            return None
        if isinstance(item, dict):
            return {str(k): clean(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [clean(v) for v in item]
        return item
    return json.dumps(clean(value), ensure_ascii=False, allow_nan=False)


def validate(code, start, end, frequency, fq, limit):
    if not re.fullmatch(r"\d{6}", code):
        raise ValueError("code must be a six-digit security code, e.g. 512040")
    for value in (start, end):
        if not re.fullmatch(r"\d{8}", value):
            raise ValueError("Dates must use YYYYMMDD")
        datetime.datetime.strptime(value, "%Y%m%d")
    if start > end:
        raise ValueError("start must be <= end")
    if frequency not in ("1d", "1w", "1M", "1m", "5m", "15m", "30m", "60m"):
        raise ValueError("Unsupported frequency")
    if fq not in ("qfq", "hfq", "none"):
        raise ValueError("fq must be qfq, hfq, or none")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer between 1 and 1000")
    max_days = 31 if frequency.endswith("m") else 3660
    if (datetime.datetime.strptime(end, "%Y%m%d") - datetime.datetime.strptime(start, "%Y%m%d")).days > max_days:
        raise ValueError("Split queries into at most 31 days for minutes, 3660 days for daily/weekly/monthly")


@mcp.tool()
def stockdb_get_data(code: str, start: str, end: str, frequency: str = "1d",
                     fq: str = "qfq", limit: int = 250):
    """Read local stock/ETF OHLCV. Dates YYYYMMDD. Minute queries <=31 days.
    Returns the most recent limit rows in the date range, ordered ascending.
    fq: qfq=forward-adjusted, hfq=backward-adjusted, none=unadjusted.
    Empty rows mean no local data, not zero prices. Query smaller windows for pagination.
    """
    validate(code, start, end, frequency, fq, limit)
    rows = rd.get_data(code, start=start, end=end, frequency=frequency,
                       fq=None if fq == "none" else fq, desc=True, limit=limit + 1)
    truncated = len(rows) > limit
    rows = list(reversed(rows[:limit]))
    return json_result({"source": "local_stockdb", "code": code,
                        "frequency": frequency, "fq": fq, "start": start, "end": end,
                        "row_count": len(rows), "truncated": truncated, "rows": rows})


@mcp.tool()
def stockdb_get_indicators(code: str, start: str, end: str,
                           name: str = "ma", frequency: str = "1d",
                           fq: str = "qfq", limit: int = 100):
    """Calculate one of ma/macd/kdj/rsi/boll using default SDK parameters.
    Uses data within the specified window; include earlier dates for warm-up.
    Leading null indicator values represent insufficient warm-up, not zero.
    Returns most recent limit rows. Dates YYYYMMDD.
    """
    validate(code, start, end, frequency, fq, limit)
    if name not in ("ma", "macd", "kdj", "rsi", "boll"):
        raise ValueError("Supported indicators: ma, macd, kdj, rsi, boll")
    rows = zb.get(name, code, start=start, end=end, frequency=frequency,
                  fq=None if fq == "none" else fq)
    return json_result({"source": "local_stockdb", "code": code, "name": name,
                        "frequency": frequency, "fq": fq,
                        "truncated": len(rows) > limit, "rows": rows[-limit:]})


@mcp.tool()
def stockdb_get_boards(code: str, category: int = 1):
    """Read a security's board mapping: 0=concept, 1/2/3=Shenwan industry levels.
    Empty results can be normal for ETFs. This tool does not fetch online data.
    """
    if not re.fullmatch(r"\d{6}", code) or category not in (0, 1, 2, 3):
        raise ValueError("Use a six-digit code and category 0..3")
    return json_result(bk.get(code, category))


if __name__ == "__main__":
    asyncio.run(mcp.run_stdio_async())
