"""Viprasol Tech - Ping-Pong Market Making script for Hummingbot.

A Hummingbot ``ScriptStrategyBase`` that quotes *one side at a time* and
"ping-pongs" between buying and selling. After a buy fills it flips to
quoting an ask (to unwind the inventory it just acquired) and vice
versa. Combined with inventory skew this gives a low-footprint maker
that naturally mean-reverts its position rather than holding two-sided
quotes at all times.

Why ping-pong?

* You only show liquidity on the side you *want* filled next, so you are
  less exposed to being picked off on both sides in a trending market.
* It pairs cleanly with an inventory target: the skew decides *how much*
  to quote, ping-pong decides *which side*.

Install and run (Hummingbot must already be installed - see the README):

    # copy this file into hummingbot/scripts/, then in the client:
    >>> start --script viprasol_pingpong_script.py

Disclaimer: educational software, not financial advice. Market making
exposes you to inventory and adverse-selection risk. Use paper-trade
connectors first and trade at your own risk.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from hummingbot.connector.connector_base import ConnectorBase
from hummingbot.core.data_type.common import OrderType, PriceType, TradeType
from hummingbot.core.data_type.order_candidate import OrderCandidate
from hummingbot.core.event.events import OrderFilledEvent
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase

ZERO = Decimal("0")
ONE = Decimal("1")


class ViprasolPingPongMarketMaking(ScriptStrategyBase):
    """A one-side-at-a-time, inventory-aware ping-pong market maker.

    State machine per cycle:

    * ``BUY`` phase  -> quote a single bid. On fill, flip to ``SELL``.
    * ``SELL`` phase -> quote a single ask. On fill, flip to ``BUY``.

    Inventory skew nudges the resting size up or down so the position
    drifts back toward the configured base target over many round-trips.
    """

    # --- Market ---------------------------------------------------------------
    exchange: str = "binance_paper_trade"
    trading_pair: str = "BTC-USDT"

    # --- Spread (fractions; 0.006 == 0.60%) -----------------------------------
    bid_spread: Decimal = Decimal("0.006")
    ask_spread: Decimal = Decimal("0.006")
    min_spread: Decimal = Decimal("0.0005")
    max_spread: Decimal = Decimal("0.05")

    # --- Order sizing ---------------------------------------------------------
    order_amount: Decimal = Decimal("0.01")

    # --- Inventory management -------------------------------------------------
    inventory_skew_enabled: bool = True
    inventory_target_base_pct: Decimal = Decimal("0.5")
    inventory_range_multiplier: Decimal = Decimal("1")

    # --- Order refresh / age --------------------------------------------------
    order_refresh_time: int = 30
    order_refresh_tolerance: Decimal = Decimal("0.002")
    max_order_age: int = 1800
    filled_order_delay: int = 10

    # --- Kill-switch ----------------------------------------------------------
    kill_switch_enabled: bool = True
    kill_switch_pnl_pct: Decimal = Decimal("-0.05")

    # --- Reference price ------------------------------------------------------
    price_source: PriceType = PriceType.MidPrice

    markets: dict[str, set[str]] = {exchange: {trading_pair}}

    def __init__(self, connectors: dict[str, ConnectorBase]) -> None:
        super().__init__(connectors)
        self.create_timestamp: float = 0.0
        # The side we are currently quoting. Start by buying inventory.
        self.phase: TradeType = TradeType.BUY
        # Reference price the resting quote was built from.
        self._quote_ref_price: Decimal = ZERO
        self._order_birth: dict[str, float] = {}
        self._start_value: Decimal | None = None
        self._kill_switch_tripped: bool = False
        self._round_trips: int = 0

    # --- Connector helpers ----------------------------------------------------
    @property
    def connector(self) -> ConnectorBase:
        return self.connectors[self.exchange]

    def reference_price(self) -> Decimal:
        return self.connector.get_price_by_type(self.trading_pair, self.price_source)

    def _base_quote(self) -> tuple[str, str]:
        base, quote = self.trading_pair.split("-")
        return base, quote

    # --- Tick loop ------------------------------------------------------------
    def on_tick(self) -> None:
        ref_price = self.reference_price()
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
        self._quote_ref_price = ref_price
        self.create_timestamp = self.order_refresh_time + self.current_timestamp

    def _should_refresh(self, ref_price: Decimal) -> bool:
        if self.create_timestamp > self.current_timestamp:
            return self._reference_drift(ref_price) > self.order_refresh_tolerance
        return True

    def _reference_drift(self, ref_price: Decimal) -> Decimal:
        active = self.get_active_orders(connector_name=self.exchange)
        if not active or ref_price <= ZERO or self._quote_ref_price <= ZERO:
            return ZERO
        # Measure against the price we quoted from, not the order price: the
        # order always sits a full spread away from the reference price.
        return abs(ref_price - self._quote_ref_price) / self._quote_ref_price

    # --- Inventory skew -------------------------------------------------------
    def _clamp_spread(self, spread: Decimal) -> Decimal:
        return max(self.min_spread, min(self.max_spread, spread))

    def inventory_size_factor(self, ref_price: Decimal, side: TradeType) -> Decimal:
        """Scale resting size in [0, 2] based on inventory drift."""
        if not self.inventory_skew_enabled or ref_price <= ZERO:
            return ONE
        base, quote = self._base_quote()
        base_bal = Decimal(str(self.connector.get_balance(base)))
        quote_bal = Decimal(str(self.connector.get_balance(quote)))
        base_value = base_bal * ref_price
        total = base_value + quote_bal
        if total <= ZERO:
            return ONE
        base_pct = base_value / total
        drift = (base_pct - self.inventory_target_base_pct) * self.inventory_range_multiplier
        drift = max(Decimal("-1"), min(ONE, drift))
        if side == TradeType.BUY:
            return max(ZERO, ONE - drift)  # too much base -> buy less
        return max(ZERO, ONE + drift)      # too much base -> sell more

    # --- Proposal -------------------------------------------------------------
    def create_proposal(self, ref_price: Decimal) -> list[OrderCandidate]:
        if ref_price <= ZERO:
            return []
        size = self.order_amount * self.inventory_size_factor(ref_price, self.phase)
        if size <= ZERO:
            return []

        if self.phase == TradeType.BUY:
            price = ref_price * (ONE - self._clamp_spread(self.bid_spread))
        else:
            price = ref_price * (ONE + self._clamp_spread(self.ask_spread))

        return [
            OrderCandidate(
                trading_pair=self.trading_pair,
                is_maker=True,
                order_type=OrderType.LIMIT,
                order_side=self.phase,
                amount=size,
                price=price,
            )
        ]

    def adjust_proposal_to_budget(
        self, proposal: list[OrderCandidate]
    ) -> list[OrderCandidate]:
        if not proposal:
            return []
        return self.connector.budget_checker.adjust_candidates(proposal, all_or_none=False)

    # --- Placement ------------------------------------------------------------
    def place_orders(self, proposal: list[OrderCandidate]) -> None:
        for order in proposal:
            self.place_order(order)

    def place_order(self, order: OrderCandidate) -> None:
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
        for order in self.get_active_orders(connector_name=self.exchange):
            self.cancel(self.exchange, order.trading_pair, order.client_order_id)
            self._order_birth.pop(order.client_order_id, None)

    def _expire_aged_orders(self) -> None:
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
        if not self._start_value or self._start_value <= ZERO:
            return ZERO
        return (self._portfolio_value() - self._start_value) / self._start_value

    def _check_kill_switch(self) -> bool:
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
        side = "BUY" if event.trade_type == TradeType.BUY else "SELL"
        msg = (
            f"{side} {round(event.amount, 8)} {event.trading_pair} "
            f"@ {round(event.price, 2)} on {self.exchange}"
        )
        self.log_with_clock(logging.INFO, msg)
        self.notify_hb_app_with_timestamp(msg)
        self._order_birth.pop(event.order_id, None)

        # Ping-pong: flip to the opposite side after a fill.
        if event.trade_type == self.phase:
            if self.phase == TradeType.SELL:
                self._round_trips += 1
            self.phase = (
                TradeType.SELL if self.phase == TradeType.BUY else TradeType.BUY
            )
        # Brief cooldown before quoting the new side.
        self.create_timestamp = self.filled_order_delay + self.current_timestamp

    # --- Status ---------------------------------------------------------------
    def format_status(self) -> str:
        if not self.ready_to_trade:
            return "Market connectors are not ready yet."

        ref_price = self.reference_price()
        phase = "BUY" if self.phase == TradeType.BUY else "SELL"
        lines: list[str] = []
        lines.append("  Strategy : Viprasol Ping-Pong Market Making")
        lines.append(f"  Exchange : {self.exchange}")
        lines.append(f"  Pair     : {self.trading_pair}")
        lines.append(f"  Ref price: {ref_price:.2f}")
        lines.append(f"  Phase    : quoting {phase}")
        lines.append(f"  Round-trips completed: {self._round_trips}")
        lines.append(
            f"  PnL      : {self.session_pnl_pct():.2%} session "
            f"| kill-switch {'TRIPPED' if self._kill_switch_tripped else 'armed'}"
        )

        active = self.get_active_orders(connector_name=self.exchange)
        lines.append(f"  Active orders: {len(active)}")
        for order in active:
            s = "buy " if order.is_buy else "sell"
            lines.append(f"    {s} {order.quantity} @ {order.price}")
        return "\n".join(lines)
