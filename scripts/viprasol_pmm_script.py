"""Viprasol Tech - Pure Market Making script for Hummingbot.

A self-contained Hummingbot ``ScriptStrategyBase`` that quotes a single
trading pair on both sides of the mid price. Beyond the textbook
"fixed-spread, fixed-size" loop, this script layers on the controls a
real market maker relies on:

* **Inventory skew** - shift the bid/ask sizes (and optionally the
  prices) so the book pulls your base balance back toward a target.
* **Dynamic spreads** - widen quotes when realized volatility rises so
  you are paid more to take on risk in fast markets.
* **Multi-level quoting** - stack several orders per side at a fixed
  level spacing to capture more of the book.
* **Order refresh + max-age logic** - rebuild quotes on a cadence, *or*
  early-refresh when the reference price drifts past a tolerance, *or*
  force-cancel any single order that has lived too long.
* **Kill-switch** - automatically stop quoting if the session loss
  exceeds a configured threshold (a hard risk stop).

This is the *scripting* equivalent of Hummingbot's built-in
``pure_market_making`` strategy, but with the knobs exposed as plain
class attributes so it reads as a teaching example while remaining a
valid, runnable strategy.

Install and run (Hummingbot must already be installed - see the README):

    # copy this file into hummingbot/scripts/, then in the client:
    >>> start --script viprasol_pmm_script.py

Disclaimer: educational software, not financial advice. Market making
exposes you to inventory and adverse-selection risk. Use paper-trade
connectors first and trade at your own risk.
"""

from __future__ import annotations

import logging
from collections import deque
from decimal import Decimal
from statistics import pstdev
from typing import Deque

from hummingbot.connector.connector_base import ConnectorBase
from hummingbot.core.data_type.common import OrderType, PriceType, TradeType
from hummingbot.core.data_type.order_candidate import OrderCandidate
from hummingbot.core.event.events import OrderFilledEvent
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase

ZERO = Decimal("0")
ONE = Decimal("1")


class ViprasolPureMarketMaking(ScriptStrategyBase):
    """A configurable pure market making strategy.

    On every refresh cycle the strategy:

    1. reads the current reference price from the connector's order book,
    2. measures short-term volatility to scale the quoted spread,
    3. derives bid(s) below and ask(s) above the reference price,
    4. skews per-side order size toward an inventory target,
    5. budget-checks the proposal against available balances, and
    6. cancels stale orders and places the fresh quotes -- unless the
       kill-switch has tripped.
    """

    # --- Market ---------------------------------------------------------------
    exchange: str = "binance_paper_trade"
    trading_pair: str = "BTC-USDT"

    # --- Spread (fractions; 0.005 == 0.50%) -----------------------------------
    bid_spread: Decimal = Decimal("0.005")
    ask_spread: Decimal = Decimal("0.005")
    # Floor/ceiling applied after dynamic widening so spreads stay sane.
    min_spread: Decimal = Decimal("0.0005")
    max_spread: Decimal = Decimal("0.05")

    # --- Dynamic spread (volatility scaling) ----------------------------------
    dynamic_spread_enabled: bool = True
    # Lookback (number of ticks) used to estimate realized volatility.
    volatility_window: int = 30
    # Spread multiplier per unit of realized volatility. The effective
    # spread is base_spread * (1 + volatility_sensitivity * realized_vol).
    volatility_sensitivity: Decimal = Decimal("8")

    # --- Order sizing ---------------------------------------------------------
    # Base-asset amount quoted per side at level 1 (here, BTC per order).
    order_amount: Decimal = Decimal("0.01")

    # --- Multi-level quoting --------------------------------------------------
    order_levels: int = 1
    # Extra spread added per level beyond level 1 (fraction).
    order_level_spread: Decimal = Decimal("0.001")
    # Multiplier applied to ``order_amount`` for each deeper level.
    order_level_amount_pct: Decimal = Decimal("0")

    # --- Inventory management -------------------------------------------------
    inventory_skew_enabled: bool = True
    # Target share of total portfolio value held in the BASE asset.
    inventory_target_base_pct: Decimal = Decimal("0.5")
    # How aggressively size is shifted when inventory drifts from target.
    # 0 == no skew; 1 == one side can be fully zeroed at the band edge.
    inventory_range_multiplier: Decimal = Decimal("1")

    # --- Order refresh / age --------------------------------------------------
    # Seconds between full refresh cycles.
    order_refresh_time: int = 30
    # Early-refresh if the reference price drifts more than this fraction.
    order_refresh_tolerance: Decimal = Decimal("0.002")
    # Force-cancel any single order older than this many seconds.
    max_order_age: int = 1800
    # Cooldown after a fill before re-quoting (seconds).
    filled_order_delay: int = 10

    # --- Kill-switch ----------------------------------------------------------
    kill_switch_enabled: bool = True
    # Stop quoting if cumulative session PnL drops below this fraction of
    # the starting portfolio value (e.g. -0.05 == stop after a 5% loss).
    kill_switch_pnl_pct: Decimal = Decimal("-0.05")

    # --- Reference price ------------------------------------------------------
    price_source: PriceType = PriceType.MidPrice

    # Hummingbot reads ``markets`` to know which connectors to start.
    markets: dict[str, set[str]] = {exchange: {trading_pair}}

    def __init__(self, connectors: dict[str, ConnectorBase]) -> None:
        super().__init__(connectors)
        self.create_timestamp: float = 0.0
        self._price_history: Deque[Decimal] = deque(maxlen=self.volatility_window)
        self._order_birth: dict[str, float] = {}
        self._start_value: Decimal | None = None
        self._realized_pnl: Decimal = ZERO
        self._kill_switch_tripped: bool = False
        self._last_volatility: Decimal = ZERO

    # --- Connector helpers ----------------------------------------------------
    @property
    def connector(self) -> ConnectorBase:
        """The single connector this strategy trades on."""
        return self.connectors[self.exchange]

    def reference_price(self) -> Decimal:
        """Current reference (mid) price from the order book."""
        return self.connector.get_price_by_type(self.trading_pair, self.price_source)

    def _base_quote(self) -> tuple[str, str]:
        base, quote = self.trading_pair.split("-")
        return base, quote

    # --- Tick loop ------------------------------------------------------------
    def on_tick(self) -> None:
        """Called by the clock on every tick.

        We sample the price for volatility, evaluate risk stops, then
        rebuild quotes when the refresh condition is met.
        """
        ref_price = self.reference_price()
        if ref_price and ref_price > ZERO:
            self._price_history.append(ref_price)

        self._init_start_value()
        self._expire_aged_orders()

        if self.kill_switch_enabled and self._check_kill_switch():
            self.cancel_all_orders()
            return

        if not self._should_refresh(ref_price):
            return

        self.cancel_all_orders()
        proposal = self.create_proposal(ref_price)
        adjusted = self.adjust_proposal_to_budget(proposal)
        self.place_orders(adjusted)
        self.create_timestamp = self.order_refresh_time + self.current_timestamp

    def _should_refresh(self, ref_price: Decimal) -> bool:
        """Refresh on cadence, or early if price drifts past tolerance."""
        if self.create_timestamp > self.current_timestamp:
            # Time has not elapsed -- only early-refresh on large drift.
            return self._reference_drift(ref_price) > self.order_refresh_tolerance
        return True

    def _reference_drift(self, ref_price: Decimal) -> Decimal:
        """Fractional move of the reference price vs. our live quotes."""
        active = self.get_active_orders(connector_name=self.exchange)
        if not active or ref_price <= ZERO:
            return ZERO
        bids = [o.price for o in active if o.is_buy]
        asks = [o.price for o in active if not o.is_buy]
        if not bids or not asks:
            return ZERO
        quoted_mid = (max(bids) + min(asks)) / Decimal("2")
        if quoted_mid <= ZERO:
            return ZERO
        return abs(ref_price - quoted_mid) / quoted_mid

    # --- Volatility / dynamic spread ------------------------------------------
    def realized_volatility(self) -> Decimal:
        """Population stdev of tick-to-tick returns over the window."""
        prices = list(self._price_history)
        if len(prices) < 3:
            return ZERO
        returns = []
        for prev, cur in zip(prices, prices[1:]):
            if prev > ZERO:
                returns.append(float((cur - prev) / prev))
        if len(returns) < 2:
            return ZERO
        vol = Decimal(str(pstdev(returns)))
        self._last_volatility = vol
        return vol

    def effective_spread(self, base_spread: Decimal) -> Decimal:
        """Scale a base spread by realized volatility, then clamp."""
        spread = base_spread
        if self.dynamic_spread_enabled:
            vol = self.realized_volatility()
            spread = base_spread * (ONE + self.volatility_sensitivity * vol)
        return max(self.min_spread, min(self.max_spread, spread))

    # --- Inventory skew -------------------------------------------------------
    def inventory_ratios(self, ref_price: Decimal) -> tuple[Decimal, Decimal]:
        """Return (bid_size_factor, ask_size_factor) in [0, 2].

        When the base share equals the target both factors are 1. When we
        hold too much base, the ask side is up-weighted and the bid side
        down-weighted (sell more, buy less), and vice versa.
        """
        if not self.inventory_skew_enabled or ref_price <= ZERO:
            return ONE, ONE
        base, quote = self._base_quote()
        base_bal = Decimal(str(self.connector.get_balance(base)))
        quote_bal = Decimal(str(self.connector.get_balance(quote)))
        base_value = base_bal * ref_price
        total = base_value + quote_bal
        if total <= ZERO:
            return ONE, ONE
        base_pct = base_value / total
        # Signed drift from target, scaled by the range multiplier.
        drift = (base_pct - self.inventory_target_base_pct) * self.inventory_range_multiplier
        drift = max(Decimal("-1"), min(ONE, drift))
        bid_factor = ONE - drift  # too much base -> buy less
        ask_factor = ONE + drift  # too much base -> sell more
        return max(ZERO, bid_factor), max(ZERO, ask_factor)

    # --- Proposal construction ------------------------------------------------
    def create_proposal(self, ref_price: Decimal) -> list[OrderCandidate]:
        """Build a multi-level, inventory-skewed set of orders."""
        if ref_price <= ZERO:
            return []

        bid_factor, ask_factor = self.inventory_ratios(ref_price)
        bid_spread = self.effective_spread(self.bid_spread)
        ask_spread = self.effective_spread(self.ask_spread)

        candidates: list[OrderCandidate] = []
        for level in range(self.order_levels):
            level_offset = self.order_level_spread * Decimal(level)
            size_mult = ONE + self.order_level_amount_pct * Decimal(level)

            buy_price = ref_price * (ONE - bid_spread - level_offset)
            sell_price = ref_price * (ONE + ask_spread + level_offset)

            buy_amount = self.order_amount * size_mult * bid_factor
            sell_amount = self.order_amount * size_mult * ask_factor

            if buy_amount > ZERO:
                candidates.append(
                    OrderCandidate(
                        trading_pair=self.trading_pair,
                        is_maker=True,
                        order_type=OrderType.LIMIT,
                        order_side=TradeType.BUY,
                        amount=buy_amount,
                        price=buy_price,
                    )
                )
            if sell_amount > ZERO:
                candidates.append(
                    OrderCandidate(
                        trading_pair=self.trading_pair,
                        is_maker=True,
                        order_type=OrderType.LIMIT,
                        order_side=TradeType.SELL,
                        amount=sell_amount,
                        price=sell_price,
                    )
                )
        return candidates

    def adjust_proposal_to_budget(
        self, proposal: list[OrderCandidate]
    ) -> list[OrderCandidate]:
        """Trim order sizes so they fit the available balances."""
        if not proposal:
            return []
        return self.connector.budget_checker.adjust_candidates(proposal, all_or_none=False)

    # --- Order placement ------------------------------------------------------
    def place_orders(self, proposal: list[OrderCandidate]) -> None:
        """Submit each candidate that survived the budget check."""
        for order in proposal:
            self.place_order(order)

    def place_order(self, order: OrderCandidate) -> None:
        """Route a single candidate to the correct buy/sell call."""
        if order.amount <= ZERO:
            return
        if order.order_side == TradeType.SELL:
            cid = self.sell(
                connector_name=self.exchange,
                trading_pair=order.trading_pair,
                amount=order.amount,
                order_type=order.order_type,
                price=order.price,
            )
        else:
            cid = self.buy(
                connector_name=self.exchange,
                trading_pair=order.trading_pair,
                amount=order.amount,
                order_type=order.order_type,
                price=order.price,
            )
        if cid:
            self._order_birth[cid] = self.current_timestamp

    def cancel_all_orders(self) -> None:
        """Cancel every live order tracked for this connector."""
        for order in self.get_active_orders(connector_name=self.exchange):
            self.cancel(self.exchange, order.trading_pair, order.client_order_id)
            self._order_birth.pop(order.client_order_id, None)

    def _expire_aged_orders(self) -> None:
        """Cancel any single order that has exceeded ``max_order_age``."""
        if self.max_order_age <= 0:
            return
        for order in self.get_active_orders(connector_name=self.exchange):
            born = self._order_birth.get(order.client_order_id)
            if born is None:
                self._order_birth[order.client_order_id] = self.current_timestamp
                continue
            if self.current_timestamp - born >= self.max_order_age:
                self.cancel(self.exchange, order.trading_pair, order.client_order_id)
                self._order_birth.pop(order.client_order_id, None)

    # --- Risk: kill-switch ----------------------------------------------------
    def _portfolio_value(self) -> Decimal:
        """Mark-to-market value of base + quote in quote terms."""
        ref_price = self.reference_price()
        base, quote = self._base_quote()
        base_bal = Decimal(str(self.connector.get_balance(base)))
        quote_bal = Decimal(str(self.connector.get_balance(quote)))
        return base_bal * ref_price + quote_bal

    def _init_start_value(self) -> None:
        if self._start_value is None and self.ready_to_trade:
            value = self._portfolio_value()
            if value > ZERO:
                self._start_value = value

    def session_pnl_pct(self) -> Decimal:
        """Session PnL as a fraction of starting portfolio value."""
        if not self._start_value or self._start_value <= ZERO:
            return ZERO
        return (self._portfolio_value() - self._start_value) / self._start_value

    def _check_kill_switch(self) -> bool:
        """Return True (and latch) once the loss threshold is breached."""
        if self._kill_switch_tripped:
            return True
        if self.session_pnl_pct() <= self.kill_switch_pnl_pct:
            self._kill_switch_tripped = True
            msg = (
                f"KILL-SWITCH tripped: session PnL "
                f"{self.session_pnl_pct():.2%} <= {self.kill_switch_pnl_pct:.2%}. "
                f"Quoting halted; cancel via `stop`."
            )
            self.log_with_clock(logging.WARNING, msg)
            self.notify_hb_app_with_timestamp(msg)
            return True
        return False

    # --- Events ---------------------------------------------------------------
    def did_fill_order(self, event: OrderFilledEvent) -> None:
        """Log fills, track PnL, and apply the filled-order delay."""
        side = "BUY" if event.trade_type == TradeType.BUY else "SELL"
        notional = Decimal(str(event.amount)) * Decimal(str(event.price))
        # Buys spend quote, sells earn quote (fees ignored for clarity).
        if event.trade_type == TradeType.BUY:
            self._realized_pnl -= notional
        else:
            self._realized_pnl += notional

        msg = (
            f"{side} {round(event.amount, 8)} {event.trading_pair} "
            f"@ {round(event.price, 2)} on {self.exchange}"
        )
        self.log_with_clock(logging.INFO, msg)
        self.notify_hb_app_with_timestamp(msg)

        self._order_birth.pop(event.order_id, None)
        # Hold off re-quoting briefly so we are not immediately re-filled.
        self.create_timestamp = self.filled_order_delay + self.current_timestamp

    # --- Status ---------------------------------------------------------------
    def format_status(self) -> str:
        """Custom status block shown by the `status` command."""
        if not self.ready_to_trade:
            return "Market connectors are not ready yet."

        ref_price = self.reference_price()
        bid_factor, ask_factor = self.inventory_ratios(ref_price)
        lines: list[str] = []
        lines.append("  Strategy : Viprasol Pure Market Making")
        lines.append(f"  Exchange : {self.exchange}")
        lines.append(f"  Pair     : {self.trading_pair}")
        lines.append(f"  Ref price: {ref_price:.2f}")
        lines.append(
            f"  Spreads  : bid {self.effective_spread(self.bid_spread):.4%} "
            f"/ ask {self.effective_spread(self.ask_spread):.4%} "
            f"(vol {self._last_volatility:.4%})"
        )
        lines.append(
            f"  Skew     : bid x{bid_factor:.2f} / ask x{ask_factor:.2f} "
            f"(target base {self.inventory_target_base_pct:.0%})"
        )
        lines.append(f"  Levels   : {self.order_levels} x {self.order_amount}")
        lines.append(
            f"  PnL      : {self.session_pnl_pct():.2%} session "
            f"| kill-switch {'TRIPPED' if self._kill_switch_tripped else 'armed'}"
        )

        active = self.get_active_orders(connector_name=self.exchange)
        lines.append(f"  Active orders: {len(active)}")
        for order in active:
            side = "buy " if order.is_buy else "sell"
            lines.append(f"    {side} {order.quantity} @ {order.price}")
        return "\n".join(lines)
