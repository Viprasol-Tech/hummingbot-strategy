"""Refresh-cadence tests for the ping-pong script.

Hummingbot is not installed here, so the few names the script imports are
replaced with minimal stand-ins before the script is loaded.
"""

import enum
import importlib.util
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "viprasol_pingpong_script.py"


class FakeStrategyBase:
    def __init__(self, connectors):
        self.connectors = connectors
        self.current_timestamp = 0.0
        self.ready_to_trade = True
        self.active = []
        self.placed = 0

    def get_active_orders(self, connector_name):
        return list(self.active)

    def _place(self, is_buy, amount, price):
        self.placed += 1
        cid = f"order-{self.placed}"
        self.active.append(
            SimpleNamespace(client_order_id=cid, trading_pair="BTC-USDT",
                            is_buy=is_buy, quantity=amount, price=price)
        )
        return cid

    def buy(self, connector_name, trading_pair, amount, order_type, price):
        return self._place(True, amount, price)

    def sell(self, connector_name, trading_pair, amount, order_type, price):
        return self._place(False, amount, price)

    def cancel(self, connector_name, trading_pair, order_id):
        self.active = [o for o in self.active if o.client_order_id != order_id]


def load_script():
    names = {
        "hummingbot.connector.connector_base": {"ConnectorBase": object},
        "hummingbot.core.data_type.common": {
            "OrderType": enum.Enum("OrderType", "LIMIT"),
            "PriceType": enum.Enum("PriceType", "MidPrice"),
            "TradeType": enum.Enum("TradeType", "BUY SELL"),
        },
        "hummingbot.core.data_type.order_candidate": {"OrderCandidate": SimpleNamespace},
        "hummingbot.core.event.events": {"OrderFilledEvent": SimpleNamespace},
        "hummingbot.strategy.script_strategy_base": {"ScriptStrategyBase": FakeStrategyBase},
    }
    for name, attrs in names.items():
        module = types.ModuleType(name)
        vars(module).update(attrs)
        sys.modules[name] = module
    spec = importlib.util.spec_from_file_location("viprasol_pingpong_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PingPongRefreshTest(unittest.TestCase):
    def setUp(self):
        self.price = Decimal("100")
        connector = SimpleNamespace(
            get_price_by_type=lambda pair, price_type: self.price,
            get_balance=lambda asset: Decimal("1") if asset == "BTC" else Decimal("100"),
            budget_checker=SimpleNamespace(
                adjust_candidates=lambda proposal, all_or_none: proposal
            ),
        )
        cls = load_script().ViprasolPingPongMarketMaking
        self.strategy = cls({cls.exchange: connector})
        self.strategy.current_timestamp = 1000.0
        self.strategy.on_tick()

    def test_quote_rests_until_order_refresh_time_when_price_is_flat(self):
        self.strategy.current_timestamp += 1
        self.strategy.on_tick()
        self.assertEqual(self.strategy.placed, 1)

    def test_quote_refreshes_early_when_price_drifts_past_tolerance(self):
        self.price = Decimal("101")
        self.strategy.current_timestamp += 1
        self.strategy.on_tick()
        self.assertEqual(self.strategy.placed, 2)

    def test_quote_refreshes_once_order_refresh_time_has_elapsed(self):
        self.strategy.current_timestamp += self.strategy.order_refresh_time
        self.strategy.on_tick()
        self.assertEqual(self.strategy.placed, 2)


if __name__ == "__main__":
    unittest.main()
