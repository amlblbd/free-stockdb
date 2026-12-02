"""Use the downloaded Windows release SDK and the running local service."""
import argparse
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "stockdb" / "pybao"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from stock_sdk import init, rd, bk, zb


def save_csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("已导出:", path)


def show(label, value):
    print("\n" + label)
    print(json.dumps(value, ensure_ascii=False, indent=2, default=str))


def main():
    parser = argparse.ArgumentParser(description="查询本地行情、计算指标并导出 CSV")
    parser.add_argument("--code", default="600633")
    parser.add_argument("--start", default="20261101")
    parser.add_argument("--end", default="20261201")
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "quickstart")
    args = parser.parse_args()
    if len(args.start) != 8 or len(args.end) != 8 or args.start > args.end:
        parser.error("日期需要 YYYYMMDD 格式，且 start <= end")

    init("127.0.0.1", 7899, warm=False)
    print("SDK:", ROOT / "stockdb" / "pybao")
    print("服务: 127.0.0.1:7899")
    universe = rd.get("股票代码").do()
    show("代码分组数量（包含股票、ETF 等，不能全部当作 A 股）",
         {key: len(codes) for key, codes in universe.items()})

    daily = rd.get_data(args.code, start=args.start, end=args.end,
                        frequency="1d", fq="qfq")
    if not daily:
        raise SystemExit("该代码/日期范围没有日线，请检查服务与已下载的数据范围。")
    show("最近 3 条日线（前复权）", daily[-3:])
    latest = str(daily[-1]["date"])[:8]
    minutes = rd.get_data(args.code, start=latest, end=latest,
                         frequency="5m", fq="qfq")
    show("最近数据日的 5 分钟线（前 3 条）", minutes[:3])
    show("所属申万一级行业", bk.get(args.code, 1))

    indicators = zb.get("ma", args.code, start=args.start, end=args.end,
                        frequency="1d", fq="qfq", n="5,10,20")
    show("MA 指标（最后 3 条；窗口不足时 NaN 为正常现象）", indicators[-3:])

    args.output.mkdir(parents=True, exist_ok=True)
    save_csv(args.output / (args.code + "_daily.csv"), daily)
    save_csv(args.output / (args.code + "_5m_" + latest + ".csv"), minutes)
    save_csv(args.output / (args.code + "_ma.csv"), indicators)


if __name__ == "__main__":
    main()
