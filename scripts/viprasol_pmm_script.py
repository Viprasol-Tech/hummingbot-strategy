"""Viprasol Tech — Pure Market Making script for Hummingbot.

A self-contained Hummingbot ``ScriptStrategyBase`` that quotes a single
trading pair on both sides of the mid price at a configurable spread,
refreshing its orders on a fixed cadence.

This is the *scripting* equivalent of Hummingbot's built-in
``pure_market_making`` strategy. It is intentionally compact so it reads
as a teaching example, while still being a valid, runnable strategy.

Install and run (Hummingbot must already be installed — see the README):

    # copy this file into hummingbot/scripts/, then in the client:
    >>> start --script viprasol_pmm_script.py

Disclaimer: educational software, not financial advice. Market making
exposes you to inventory and adverse-selection risk. Use paper-trade
connectors first and trade at your own risk.
"""

from __future__ import annotations

from decimal import Decimal

from hummingbot.connector.connector_base import ConnectorBase
from hummingbot.core.data_type.common import OrderType, PriceType, TradeType
from hummingbot.core.data_type.order_candidate import OrderCandidate
from hummingbot.core.event.events import OrderFilledEvent
from hummingbot.strategy.script_strategy_base import ScriptStrategyBase


class ViprasolPureMarketMaking(ScriptStrategyBase):
    """A minimal pure market making strategy.

    On every refresh cycle the strategy:

    1. reads the current mid price from the connector's order book,
    2. derives a bid below and an ask above the mid at ``spread``,
    3. budget-checks the proposal against available balances, and
    4. cancels any live orders and places the fresh pair.
    """

    # --- Strategy parameters (edit to taste) ---------------------------------
    exchange: str = "binance_paper_trade"
    trading_pair: str = "BTC-USDT"

    # Half-spread on each side of the mid price (0.005 == 0.50%).
    bid_spread: Decimal = Decimal("0.005")
    ask_spread: Decimal = Decimal("0.005")

    # Base-asset amount quoted per side (here, BTC per order).
    order_amount: Decimal = Decimal("0.01")

    # Seconds between refresh cycles.
    order_refresh_time: int = 30

    # Reference price used to centre the quotes.
    price_source: PriceType = PriceType.MidPrice

    # Hummingbot reads ``markets`` to know which connectors to start.
    markets: dict[str, set[str]] = {exchange: {trading_pair}}

    def __init__(self, connectors: dict[str, ConnectorBase]) -> None:
        super().__init__(connectors)
        self.create_timestamp: float = 0.0

    @property
    def connector(self) -> ConnectorBase:
        """The single connector this strategy trades on."""
        return self.connectors[self.exchange]

    def on_tick(self) -> None:
        """Called by the clock on every tick.

        We only act once ``order_refresh_time`` seconds have elapsed since
        the last refresh, then rebuild the order pair from scratch.
        """
        if self.create_timestamp > self.current_timestamp:
            return

        self.cancel_all_orders()
        proposal = self.create_proposal()
        adjusted = self.adjust_proposal_to_budget(proposal)
        self.place_orders(adjusted)
        self.create_timestamp = self.order_refresh_time + self.current_timestamp

    def create_proposal(self) -> list[OrderCandidate]:
        """Build a single buy and sell order around the reference price."""
        ref_price = self.connector.get_price_by_type(self.trading_pair, self.price_source)

        buy_price = ref_price * (Decimal("1") - self.bid_spread)
        sell_price = ref_price * (Decimal("1") + self.ask_spread)

        buy = OrderCandidate(
            trading_pair=self.trading_pair,
            is_maker=True,
            order_type=OrderType.LIMIT,
            order_side=TradeType.BUY,
            amount=self.order_amount,
            price=buy_price,
        )
        sell = OrderCandidate(
            trading_pair=self.trading_pair,
            is_maker=True,
            order_type=OrderType.LIMIT,
            order_side=TradeType.SELL,
            amount=self.order_amount,
            price=sell_price,
        )
        return [buy, sell]

    def adjust_proposal_to_budget(
        self, proposal: list[OrderCandidate]
    ) -> list[OrderCandidate]:
        """Trim order sizes so they fit the available balances."""
        return self.connector.budget_checker.adjust_candidates(proposal, all_or_none=True)

    def place_orders(self, proposal: list[OrderCandidate]) -> None:
        """Submit each candidate that survived the budget check."""
        for order in proposal:
            self.place_order(order)

    def place_order(self, order: OrderCandidate) -> None:
        """Route a single candidate to the correct buy/sell call."""
        if order.amount <= Decimal("0"):
            return
        if order.order_side == TradeType.SELL:
            self.sell(
                connector_name=self.exchange,
                trading_pair=order.trading_pair,
                amount=order.amount,
                order_type=order.order_type,
                price=order.price,
            )
        elif order.order_side == TradeType.BUY:
            self.buy(
                connector_name=self.exchange,
                trading_pair=order.trading_pair,
                amount=order.amount,
                order_type=order.order_type,
                price=order.price,
            )

    def cancel_all_orders(self) -> None:
        """Cancel every live order tracked for this connector."""
        for order in self.get_active_orders(connector_name=self.exchange):
            self.cancel(self.exchange, order.trading_pair, order.client_order_id)

    def did_fill_order(self, event: OrderFilledEvent) -> None:
        """Log fills so they are visible in the Hummingbot client."""
        side = "BUY" if event.trade_type == TradeType.BUY else "SELL"
        msg = (
            f"{side} {round(event.amount, 8)} {event.trading_pair} "
            f"@ {round(event.price, 2)} on {self.exchange}"
        )
        self.log_with_clock(20, msg)  # 20 == logging.INFO
        self.notify_hb_app_with_timestamp(msg)

    def format_status(self) -> str:
        """Custom status block shown by the `status` command."""
        if not self.ready_to_trade:
            return "Market connectors are not ready yet."

        lines: list[str] = []
        ref_price = self.connector.get_price_by_type(self.trading_pair, self.price_source)
        lines.append("  Strategy : Viprasol Pure Market Making")
        lines.append(f"  Exchange : {self.exchange}")
        lines.append(f"  Pair     : {self.trading_pair}")
        lines.append(f"  Mid price: {ref_price:.2f}")
        lines.append(f"  Spreads  : bid {self.bid_spread:%} / ask {self.ask_spread:%}")
        lines.append(f"  Amount   : {self.order_amount} (per side)")

        active = self.get_active_orders(connector_name=self.exchange)
        lines.append(f"  Active orders: {len(active)}")
        for order in active:
            side = "buy " if order.is_buy else "sell"
            lines.append(f"    {side} {order.quantity} @ {order.price}")
        return "\n".join(lines)
