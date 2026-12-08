from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from math import fsum
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    from harness.portfolio.store import PortfolioStore


class RealizedSale(BaseModel):
    trade_date: date
    symbol: str
    currency: str
    execution_ref: str
    quantity: float
    price: float
    fees: float
    avg_cost_before: float | None
    realized_pnl_local: float | None
    source: str
    correction_reason: str | None = None


class UnallocatedTradeFee(BaseModel):
    cashflow_date: date
    cashflow_ref: str
    execution_refs: list[str]
    currency: str
    amount_local: float


class RealizedOptionPremium(BaseModel):
    realized_date: date
    contract_id: int
    symbol: str
    currency: str
    realized_premium: float


class RealizedPnlReport(BaseModel):
    sales: list[RealizedSale]
    unallocated_fees: list[UnallocatedTradeFee]
    option_premiums: list[RealizedOptionPremium]
    stock_pnl_by_currency_and_symbol: dict[str, dict[str, float]]
    unallocated_fees_by_currency: dict[str, float]
    stock_pnl_after_fees_by_currency: dict[str, float]
    option_premiums_by_currency: dict[str, float]


def stock_sale_pnl(price: float, avg_cost_before: float, quantity: float, fees: float) -> float:
    return (price - avg_cost_before) * quantity - fees


def summarize_realized_pnl(
    store: PortfolioStore, *, start: date | None = None, end: date | None = None
) -> RealizedPnlReport:
    """Read realized amounts for an inclusive date range, using each event's recorded date.

    Sales with an unknown cost basis have null P&L and are omitted from subtotals.
    All amounts retain their local currency and full precision.
    """
    if start is not None and end is not None and start > end:
        raise ValueError("start must be on or before end")
    first = (start or date.min).isoformat()
    last = (end or date.max).isoformat()
    with store.connect(read_only=True) as conn:
        conn.execute("BEGIN")
        trades = conn.execute(
            """
            SELECT substr(occurred_at, 1, 10) AS trade_date, symbol, source, payload_json
            FROM portfolio_events
            WHERE event_type = 'trade' AND substr(symbol, 1, 5) <> 'CASH_'
                AND json_extract(payload_json, '$.side') = 'sell'
                AND substr(occurred_at, 1, 10) BETWEEN ? AND ?
            ORDER BY occurred_at, id
            """,
            (first, last),
        ).fetchall()
        fee_rows = conn.execute(
            """
            SELECT substr(cashflow.occurred_at, 1, 10) AS cashflow_date,
                annotation.payload_json AS annotation_payload, cashflow.payload_json AS cashflow_payload
            FROM portfolio_events AS annotation
            JOIN portfolio_events AS cashflow
                ON cashflow.event_id = 'cashflow:' || json_extract(annotation.payload_json, '$.cashflow_ref')
                AND cashflow.event_type = 'cashflow'
            WHERE annotation.event_type = 'trade_fee_annotation'
                AND substr(cashflow.occurred_at, 1, 10) BETWEEN ? AND ?
            ORDER BY cashflow.occurred_at, cashflow.id
            """,
            (first, last),
        ).fetchall()
        options = conn.execute(
            """
            SELECT COALESCE(assigned_date, closed_date) AS realized_date,
                id AS contract_id, underlying_symbol AS symbol, currency, realized_premium
            FROM option_contracts
            WHERE realized_premium IS NOT NULL AND COALESCE(assigned_date, closed_date) BETWEEN ? AND ?
            ORDER BY realized_date, id
            """,
            (first, last),
        ).fetchall()

    sales: list[RealizedSale] = []
    sale_amounts: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in trades:
        payload = json.loads(row["payload_json"])
        avg_cost = payload.get("avg_cost_before", payload.get("new_avg_cost"))
        pnl = payload.get("realized_pnl_local")
        if pnl is None and avg_cost is not None:
            pnl = stock_sale_pnl(payload["price"], avg_cost, payload["quantity"], payload["fees"])
        sale = RealizedSale(
            trade_date=row["trade_date"],
            symbol=row["symbol"],
            currency=payload["currency"],
            execution_ref=payload["execution_ref"],
            quantity=payload["quantity"],
            price=payload["price"],
            fees=payload["fees"],
            avg_cost_before=avg_cost,
            realized_pnl_local=pnl,
            source=row["source"],
            correction_reason=payload.get("correction_reason"),
        )
        sales.append(sale)
        if pnl is not None:
            sale_amounts[sale.currency, sale.symbol].append(pnl)

    fees: list[UnallocatedTradeFee] = []
    fee_amounts: dict[str, list[float]] = defaultdict(list)
    for row in fee_rows:
        cashflow = json.loads(row["cashflow_payload"])
        fee = UnallocatedTradeFee(
            cashflow_date=row["cashflow_date"],
            currency=cashflow["currency"],
            amount_local=cashflow["amount_local"],
            **json.loads(row["annotation_payload"]),
        )
        fees.append(fee)
        fee_amounts[fee.currency].append(fee.amount_local)

    premiums = [RealizedOptionPremium.model_validate(dict(row)) for row in options]
    premium_amounts: dict[str, list[float]] = defaultdict(list)
    for premium in premiums:
        premium_amounts[premium.currency].append(premium.realized_premium)

    stock_by_currency: dict[str, dict[str, float]] = defaultdict(dict)
    for (currency, symbol), amounts in sorted(sale_amounts.items()):
        stock_by_currency[currency][symbol] = fsum(amounts)
    fees_by_currency = {currency: fsum(amounts) for currency, amounts in sorted(fee_amounts.items())}
    stock_after_fees = {
        currency: fsum([*stock_by_currency.get(currency, {}).values(), fees_by_currency.get(currency, 0.0)])
        for currency in sorted(stock_by_currency.keys() | fees_by_currency.keys())
    }
    return RealizedPnlReport(
        sales=sales,
        unallocated_fees=fees,
        option_premiums=premiums,
        stock_pnl_by_currency_and_symbol=stock_by_currency,
        unallocated_fees_by_currency=fees_by_currency,
        stock_pnl_after_fees_by_currency=stock_after_fees,
        option_premiums_by_currency={
            currency: fsum(amounts) for currency, amounts in sorted(premium_amounts.items())
        },
    )
