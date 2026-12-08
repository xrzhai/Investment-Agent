"""Print a read-only report of realized stock P&L and option premiums."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from harness.portfolio import PortfolioStore, summarize_realized_pnl

    parser = argparse.ArgumentParser(description="已实现盈亏（只读）")
    parser.add_argument("--db", type=Path, help="账本路径（默认 portfolio/data/investment.db）")
    parser.add_argument("--start", type=date.fromisoformat, help="起始日期 YYYY-MM-DD（含）")
    parser.add_argument("--end", type=date.fromisoformat, help="结束日期 YYYY-MM-DD（含）")
    args = parser.parse_args()
    store = PortfolioStore(db_path=args.db)
    if not store.db_path.is_file():
        parser.error(f"找不到账本 {store.db_path}")
    try:
        report = summarize_realized_pnl(store, start=args.start, end=args.end)
    except ValueError as exc:
        parser.error(str(exc))

    sys.stdout.reconfigure(encoding="utf-8")
    print("股票卖出明细")
    for sale in report.sales:
        pnl = sale.realized_pnl_local
        amount = f"{pnl:+.2f}" if pnl is not None else "待核实"
        correction = "（correction）" if sale.source == "correction" else ""
        print(
            f"{sale.trade_date} {sale.symbol} {sale.quantity:g} 股 @ {sale.price:g} "
            f"{sale.currency} {amount}{correction}"
        )

    print("\n股票按标的和币种汇总")
    for currency, total in report.stock_pnl_after_fees_by_currency.items():
        for symbol, amount in report.stock_pnl_by_currency_and_symbol.get(currency, {}).items():
            print(f"{symbol} {currency} {amount:+.2f}")
        if currency in report.unallocated_fees_by_currency:
            fees = report.unallocated_fees_by_currency[currency]
            print(f"未归属交易费用 {currency} {fees:+.2f}")
        print(f"股票合计 {currency} {total:+.2f}")
    if any(sale.realized_pnl_local is None for sale in report.sales):
        print("待核实的卖出尚未计入合计。")

    print("\n期权已实现权利金")
    for currency, amount in report.option_premiums_by_currency.items():
        print(f"{currency} {amount:+.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
