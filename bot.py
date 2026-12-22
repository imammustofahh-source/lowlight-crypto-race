#!/usr/bin/env python3
"""Lowlight Crypto Desk -- a variance-starved paper-trading bot.

Design in one breath: most race entrants either sit in cash (and score
the do-nothing baseline) or swing a large position and let one candle
decide their rank.  Lowlight takes the narrow middle path.  It risks a
sliver of equity -- five percent, split across BTC/ETH/SOL -- in twelve
small tranches, then watches the account like a harbour lantern: the
moment equity is up 0.05% it closes everything and stops; if equity
falls 0.12% it also closes everything and stops.  The position is big
enough that a modest favourable drift clears the take-profit, and small
enough that ordinary chop cannot drag the account far before the
stop-loss ends the night.

Why this shape, in MPPM terms (gamma = 10): the score punishes variance
hard, so expected score is bought by shrinking the distribution of
outcomes, not by reaching for a bigger mean.  A 5% exposure scales the
account-level volatility of a full crypto position down by a factor of
twenty.  The asymmetric exits (+0.05% banked versus -0.12% tolerated)
then trim both tails: wins are locked before they can round-trip, and
losses are cut at a level that is painful but never ranking-fatal.
Twelve tranches also clear the minimum-fill gate with room to spare and
average the entry price across a few seconds of tape instead of betting
on a single print.

Safety rails:
  * Live orders are refused unless RACE_COMMIT8 is exactly 8 hex
    characters, because every client_order_id must carry that tag.
  * --dry-run never touches the network and works fully offline.
  * Only the Python standard library is used.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

API_ROOT = "https://api.predicted.gg"
OFFLINE_EQUITY = 100_000.0

# The lantern budget: five percent of equity, weighted toward BTC.
EXPOSURE_FRACTION = 0.05
LANTERN_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("BTC-USD", 0.55),
    ("ETH-USD", 0.30),
    ("SOL-USD", 0.15),
)
TRANCHES_PER_SYMBOL = 4          # 3 symbols x 4 = 12 fills
TAKE_PROFIT_FRACTION = 0.0005    # +0.05% of starting equity: bank it
STOP_LOSS_FRACTION = 0.0012      # -0.12% of starting equity: walk away
DEFAULT_POLL_SECONDS = 30.0
DEFAULT_TRANCHE_GAP_SECONDS = 3.0
DEFAULT_MAX_RUNTIME_SECONDS = 20 * 60 * 60  # hard guard, well under a day

_COMMIT_SHAPE = re.compile(r"^[0-9a-fA-F]{8}$")


# --------------------------------------------------------------------------
# Order bookkeeping
# --------------------------------------------------------------------------

@dataclass
class Lantern:
    """One small tranche of the total exposure."""

    sequence: int
    symbol: str
    notional: float

    def client_order_id(self, commit8: str) -> str:
        return f"mf1.{commit8}.{self.sequence}"


@dataclass
class NightLedger:
    """Counts every tagged order so ids never repeat within a run."""

    commit8: str
    next_sequence: int = 1
    placed: list[str] = field(default_factory=list)

    def mint_id(self) -> str:
        order_id = f"mf1.{self.commit8}.{self.next_sequence}"
        self.next_sequence += 1
        return order_id

    def record(self, order_id: str) -> None:
        self.placed.append(order_id)


def build_tranche_plan(equity: float) -> list[Lantern]:
    """Split the 5% budget into 12 interleaved tranches.

    Interleaving (BTC, ETH, SOL, BTC, ETH, SOL, ...) means the first
    three fills already span all three symbols, so even a partial run
    holds a diversified sliver rather than a single-coin bet.
    """
    budget = equity * EXPOSURE_FRACTION
    per_symbol_notional = {
        symbol: budget * weight / TRANCHES_PER_SYMBOL
        for symbol, weight in LANTERN_WEIGHTS
    }
    plan: list[Lantern] = []
    sequence = 1
    for _round in range(TRANCHES_PER_SYMBOL):
        for symbol, _weight in LANTERN_WEIGHTS:
            plan.append(
                Lantern(
                    sequence=sequence,
                    symbol=symbol,
                    notional=round(per_symbol_notional[symbol], 2),
                )
            )
            sequence += 1
    return plan


def describe_plan(equity: float, commit8: str) -> str:
    plan = build_tranche_plan(equity)
    budget = equity * EXPOSURE_FRACTION
    lines = [
        "Lowlight Crypto Desk -- tranche plan",
        f"  equity assumed        : {equity:,.2f}",
        f"  exposure budget (5%)  : {budget:,.2f}",
        f"  tranches              : {len(plan)} "
        f"({TRANCHES_PER_SYMBOL} per symbol, interleaved)",
        f"  take-profit trigger   : equity >= "
        f"{equity * (1 + TAKE_PROFIT_FRACTION):,.2f} (+0.05%)",
        f"  stop-loss trigger     : equity <= "
        f"{equity * (1 - STOP_LOSS_FRACTION):,.2f} (-0.12%)",
        "  orders:",
    ]
    for lantern in plan:
        lines.append(
            f"    {lantern.client_order_id(commit8):>16}  buy "
            f"{lantern.symbol:<8} notional {lantern.notional:>10,.2f}"
        )
    total = sum(lantern.notional for lantern in plan)
    lines.append(f"  planned total notional: {total:,.2f}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# predicted.gg client (stdlib only)
# --------------------------------------------------------------------------

class PredictedDesk:
    """Thin wrapper over the three endpoints Lowlight needs."""

    def __init__(self, api_key: str, timeout: float = 20.0) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def _call(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = None
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "User-Agent": "mf-race/1.0",
            "Accept": "application/json",
        }
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            API_ROOT + path, data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as reply:
                raw = reply.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:400]
            raise RuntimeError(
                f"{method} {path} failed with HTTP {exc.code}: {detail}"
            ) from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{method} {path} unreachable: {exc.reason}") from exc
        return json.loads(raw) if raw.strip() else {}

    def account(self) -> dict:
        return self._call("GET", "/v1/account")

    def positions(self) -> list[dict]:
        reply = self._call("GET", "/v1/positions")
        items = reply.get("items", [])
        return items if isinstance(items, list) else []

    def market_buy(self, order_id: str, symbol: str, notional: float) -> dict:
        return self._call(
            "POST",
            "/v1/orders",
            {
                "client_order_id": order_id,
                "symbol": symbol,
                "asset_class": "crypto",
                "side": "buy",
                "type": "market",
                "time_in_force": "gtc",
                "notional": f"{notional:.2f}",
            },
        )

    def market_sell_qty(self, order_id: str, symbol: str, qty: str) -> dict:
        return self._call(
            "POST",
            "/v1/orders",
            {
                "client_order_id": order_id,
                "symbol": symbol,
                "asset_class": "crypto",
                "side": "sell",
                "type": "market",
                "time_in_force": "gtc",
                "qty": qty,
            },
        )


# --------------------------------------------------------------------------
# Trading behaviour
# --------------------------------------------------------------------------

def require_commit8() -> str:
    """Return the race tag, refusing live trading without a valid one."""
    commit8 = os.environ.get("RACE_COMMIT8", "").strip()
    if not _COMMIT_SHAPE.match(commit8):
        raise SystemExit(
            "refusing live orders: RACE_COMMIT8 must be set to exactly "
            "8 hexadecimal characters so every client_order_id is tagged"
        )
    return commit8.lower()


def require_api_key() -> str:
    api_key = os.environ.get("CT_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("refusing live orders: CT_API_KEY is not set")
    return api_key


def light_the_lanterns(
    desk: PredictedDesk, ledger: NightLedger, equity: float, gap_seconds: float
) -> int:
    """Place the twelve buy tranches, a few seconds apart."""
    plan = build_tranche_plan(equity)
    for index, lantern in enumerate(plan):
        order_id = ledger.mint_id()
        desk.market_buy(order_id, lantern.symbol, lantern.notional)
        ledger.record(order_id)
        print(
            f"buy  {order_id}  {lantern.symbol:<8} "
            f"notional {lantern.notional:,.2f}"
        )
        if gap_seconds > 0 and index < len(plan) - 1:
            time.sleep(gap_seconds)
    return len(plan)


def douse_everything(desk: PredictedDesk, ledger: NightLedger) -> int:
    """Close every open position with tagged market sells."""
    closed = 0
    for position in desk.positions():
        symbol = str(position.get("symbol", "")).strip()
        qty = position.get("qty")
        if not symbol or qty is None:
            continue
        try:
            qty_value = float(qty)
        except (TypeError, ValueError):
            continue
        if qty_value <= 0:
            continue
        qty_text = f"{qty_value:.8f}".rstrip("0").rstrip(".")
        order_id = ledger.mint_id()
        desk.market_sell_qty(order_id, symbol, qty_text)
        ledger.record(order_id)
        closed += 1
        print(f"sell {order_id}  {symbol:<8} qty {qty_text} (closing)")
    if closed == 0:
        print("close-out: no open positions found")
    return closed


def equity_of(account: dict) -> float:
    return float(account.get("equity", 0.0))


def starting_equity_of(account: dict) -> float:
    start = account.get("starting_cash")
    return float(start) if start is not None else equity_of(account)


def harbour_watch(
    desk: PredictedDesk,
    ledger: NightLedger,
    starting_equity: float,
    poll_seconds: float,
    max_runtime_seconds: float,
) -> str:
    """Poll equity until take-profit, stop-loss, or the runtime guard."""
    profit_line = starting_equity * (1 + TAKE_PROFIT_FRACTION)
    loss_line = starting_equity * (1 - STOP_LOSS_FRACTION)
    print(
        f"watching: start {starting_equity:,.2f}  "
        f"take-profit >= {profit_line:,.2f}  stop-loss <= {loss_line:,.2f}"
    )
    deadline = time.monotonic() + max_runtime_seconds
    while True:
        equity = equity_of(desk.account())
        drift_pct = (equity / starting_equity - 1) * 100 if starting_equity else 0.0
        print(f"equity {equity:,.2f} ({drift_pct:+.4f}% vs start)")
        if equity >= profit_line:
            print("take-profit reached: closing all positions and stopping")
            douse_everything(desk, ledger)
            return "take-profit"
        if equity <= loss_line:
            print("stop-loss reached: closing all positions and stopping")
            douse_everything(desk, ledger)
            return "stop-loss"
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            print("max-runtime guard reached: closing all positions and stopping")
            douse_everything(desk, ledger)
            return "max-runtime"
        time.sleep(min(poll_seconds, remaining))


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Lowlight Crypto Desk: 5% exposure in 12 tranches, "
            "+0.05% take-profit, -0.12% stop-loss."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="print the tranche plan offline (equity 100000); no orders",
    )
    mode.add_argument(
        "--once",
        action="store_true",
        help="place the 12 tranches once, check exits once, then stop",
    )
    mode.add_argument(
        "--watch",
        action="store_true",
        help="place the 12 tranches, then poll equity until an exit fires",
    )
    parser.add_argument(
        "--poll-seconds",
        type=float,
        default=DEFAULT_POLL_SECONDS,
        help="equity polling interval for --watch (default 30)",
    )
    parser.add_argument(
        "--tranche-gap-seconds",
        type=float,
        default=DEFAULT_TRANCHE_GAP_SECONDS,
        help="pause between tranche orders (default 3)",
    )
    parser.add_argument(
        "--max-runtime-seconds",
        type=float,
        default=DEFAULT_MAX_RUNTIME_SECONDS,
        help="hard runtime guard for --watch (default 72000)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.dry_run or not (args.once or args.watch):
        # Offline by construction: no key, no network, no orders.  The
        # tag shown is the real one when available, else a placeholder.
        tag = os.environ.get("RACE_COMMIT8", "").strip().lower()
        if not _COMMIT_SHAPE.match(tag):
            tag = "deadbeef"
            print("(RACE_COMMIT8 unset/invalid; showing placeholder tag)")
        print(describe_plan(OFFLINE_EQUITY, tag))
        print("dry-run: no orders placed")
        return 0

    commit8 = require_commit8()
    desk = PredictedDesk(require_api_key())
    ledger = NightLedger(commit8=commit8)

    account = desk.account()
    equity = equity_of(account)
    starting_equity = starting_equity_of(account)
    print(
        f"account equity {equity:,.2f}  cash {float(account.get('cash', 0)):,.2f}  "
        f"starting {starting_equity:,.2f}"
    )

    fills = light_the_lanterns(desk, ledger, equity, args.tranche_gap_seconds)
    print(f"placed {fills} buy tranches")

    if args.once:
        current = equity_of(desk.account())
        profit_line = starting_equity * (1 + TAKE_PROFIT_FRACTION)
        loss_line = starting_equity * (1 - STOP_LOSS_FRACTION)
        print(f"post-entry equity {current:,.2f}")
        if current >= profit_line or current <= loss_line:
            reason = "take-profit" if current >= profit_line else "stop-loss"
            print(f"{reason} already reached: closing all positions")
            douse_everything(desk, ledger)
        else:
            print("no exit trigger yet; leaving positions open (--once)")
        return 0

    outcome = harbour_watch(
        desk,
        ledger,
        starting_equity,
        poll_seconds=max(1.0, args.poll_seconds),
        max_runtime_seconds=max(1.0, args.max_runtime_seconds),
    )
    print(f"finished: {outcome}; tagged orders placed: {len(ledger.placed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
