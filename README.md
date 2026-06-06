<p align="center">
  <img src="docs/assets/logo.png" width="120" alt="Viprasol Tech logo">
</p>

<h1 align="center">Hummingbot Strategy — Market Making Toolkit</h1>

<p align="center">
  <strong>Production-shaped Hummingbot market-making strategies: dynamic spreads, inventory skew, ping-pong, order-age control, and a hard kill-switch.</strong><br>
  Two ready-to-run YAML configs and two <code>ScriptStrategyBase</code> scripts — drop them into your Hummingbot install and start quoting on a paper-trade connector.
</p>

<p align="center">
  <em>Built and maintained by <a href="https://viprasol.com">Viprasol Tech</a> — Fintech Experts. Full-Stack Builders.</em>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Viprasol-Tech/hummingbot-strategy?style=flat-square&color=blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/version-0.2.0-success?style=flat-square" alt="Version 0.2.0">
  <img src="https://img.shields.io/badge/Hummingbot-strategy-2EB5A6?style=flat-square" alt="Hummingbot">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white" alt="Python">
  <a href="https://t.me/viprasol_help"><img src="https://img.shields.io/badge/Telegram-support-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram"></a>
  <a href="https://github.com/Viprasol-Tech/hummingbot-strategy/stargazers"><img src="https://img.shields.io/github/stars/Viprasol-Tech/hummingbot-strategy?style=flat-square&logo=github" alt="Stars"></a>
</p>

---

> ## ⚠️ Disclaimer
> This software is for **educational purposes only** and is **not financial advice**. Market making exposes you to **inventory risk** and **adverse selection** — you can lose money even with a "neutral" strategy. Backtests and paper-trade results are **not** indicative of live performance. Always start on a **paper-trade connector**, comply with each exchange's terms and your local laws, and **use at your own risk** — Viprasol Tech assumes no responsibility for your trading results.

---

## ✨ Features

- 🐍 **Two strategy scripts** — a full two-sided maker (`viprasol_pmm_script.py`) and a one-side-at-a-time ping-pong maker (`viprasol_pingpong_script.py`), both shaped as Hummingbot `ScriptStrategyBase` subclasses.
- 📈 **Dynamic spreads** — quotes widen automatically when short-term realized volatility rises, so you are paid more to take on risk in fast markets (with a hard floor and ceiling).
- ⚖️ **Inventory skew** — per-side order sizes are shifted toward a configurable base-asset target, so the book pulls your balance back to neutral.
- 🏓 **Ping-pong mode** — quote only the side you want filled next, flip after each fill, and let inventory skew decide the size.
- 🪜 **Multi-level quoting** — stack several orders per side at a fixed level spacing to capture more of the order book.
- ⏱️ **Order-refresh & max-age logic** — refresh on a cadence, early-refresh on reference-price drift, and force-cancel any order that has lived past `max_order_age`.
- 🛑 **Kill-switch** — automatically halt all quoting once session PnL breaches a configured loss threshold.
- 🧾 **No-code path too** — two commented YAML configs for Hummingbot's built-in `pure_market_making` strategy, including a ping-pong + inventory-skew variant.

## 📦 How pure market making works

```
            ask = mid * (1 + ask_spread)   <-- you SELL here
   ----------------------------------------
            mid price (from order book)
   ----------------------------------------
            bid = mid * (1 - bid_spread)   <-- you BUY here
```

The bot continuously quotes both sides. When the market trades through one of
your quotes you earn the spread; the `order_refresh_time` re-centres the quotes
on the latest mid price so they track the market. Inventory skew and dynamic
spreads then adjust **how much** and **how far out** you quote based on your
position and the current volatility.

### Ping-pong twist

```
   phase = BUY   -> quote a bid only        ── fill ──▶  phase = SELL
   phase = SELL  -> quote an ask only       ── fill ──▶  phase = BUY
```

Instead of resting on both sides, ping-pong shows liquidity on a single side,
flips after each fill, and uses inventory skew to size the resting order. This
reduces the chance of being picked off on both sides in a trending market.

## 🚀 How to install / run on Hummingbot

> Hummingbot is **not** bundled here. Install it first — these files plug into an existing Hummingbot installation.

### 1. Install Hummingbot

```bash
# Source install (recommended for scripts):
git clone https://github.com/hummingbot/hummingbot.git
cd hummingbot
./install
conda activate hummingbot
./compile
./start
```

See the [official install docs](https://hummingbot.org/installation/) for Docker and binary options.

### 2a. Run a strategy via the YAML config (no code)

```bash
# Copy the configs into your Hummingbot conf folder:
cp conf/conf_pure_mm_viprasol.yml  /path/to/hummingbot/conf/
cp conf/conf_pingpong_viprasol.yml /path/to/hummingbot/conf/

# In the Hummingbot client (pick one):
>>> import conf_pure_mm_viprasol      # two-sided, multi-level + skew
>>> import conf_pingpong_viprasol     # hanging-order ping-pong + strong skew
>>> start
```

### 2b. Or run a strategy as a script

```bash
# Copy the scripts into Hummingbot's scripts folder:
cp scripts/viprasol_pmm_script.py      /path/to/hummingbot/scripts/
cp scripts/viprasol_pingpong_script.py /path/to/hummingbot/scripts/

# In the Hummingbot client (pick one):
>>> start --script viprasol_pmm_script.py
>>> start --script viprasol_pingpong_script.py

# Check live status (spreads, skew, PnL, kill-switch) at any time:
>>> status
```

Everything defaults to the `binance_paper_trade` connector and `BTC-USDT`, so you
can run it with **no API keys and no real funds**. Edit the connector, pair,
spreads, and `order_amount` to suit your market before going live.

## 🔧 Inputs / parameters

Script attributes (edit at the top of each `.py` file) and the equivalent YAML keys:

| Parameter | Script attribute | Config key | Default | Notes |
| --------- | ---------------- | ---------- | ------- | ----- |
| Exchange | `exchange` | `exchange` | `binance_paper_trade` | Any Hummingbot connector |
| Trading pair | `trading_pair` | `market` | `BTC-USDT` | `BASE-QUOTE` |
| Bid half-spread | `bid_spread` | `bid_spread` | `0.005` / `0.50%` | Fraction in script, percent in YAML |
| Ask half-spread | `ask_spread` | `ask_spread` | `0.005` / `0.50%` | |
| Min / max spread | `min_spread` / `max_spread` | — | `0.0005` / `0.05` | Clamp after dynamic widening |
| Dynamic spread on | `dynamic_spread_enabled` | — | `True` | Volatility-scaled spreads |
| Volatility window | `volatility_window` | — | `30` ticks | Lookback for realized vol |
| Volatility sensitivity | `volatility_sensitivity` | — | `8` | Spread multiplier per unit vol |
| Order size (base) | `order_amount` | `order_amount` | `0.01` | Per side, per level |
| Order levels | `order_levels` | `order_levels` | `1` (pmm) / `2` (config) | Quotes per side |
| Level spread | `order_level_spread` | `order_level_spread` | `0.001` / `0.30%` | Extra spread per deeper level |
| Inventory skew on | `inventory_skew_enabled` | `inventory_skew_enabled` | `True` | |
| Inventory target | `inventory_target_base_pct` | `inventory_target_base_pct` | `0.5` / `50%` | Target base share of portfolio |
| Inventory range mult | `inventory_range_multiplier` | `inventory_range_multiplier` | `1.0` | Skew aggressiveness |
| Refresh interval (s) | `order_refresh_time` | `order_refresh_time` | `30` | Full re-quote cadence |
| Refresh tolerance | `order_refresh_tolerance` | `order_refresh_tolerance_pct` | `0.002` / `0.20%` | Early-refresh on drift |
| Max order age (s) | `max_order_age` | `max_order_age` | `1800` | Force-cancel old orders |
| Filled-order delay (s) | `filled_order_delay` | `filled_order_delay` | `10` / `15` | Cooldown after a fill |
| Kill-switch on | `kill_switch_enabled` | — | `True` | |
| Kill-switch loss | `kill_switch_pnl_pct` | — | `-0.05` (−5%) | Halt quoting below this PnL |
| Price source | `price_source` | `price_source` / `price_type` | `MidPrice` | Reference price type |

## 📂 Repository layout

```
hummingbot-strategy/
├── conf/
│   ├── conf_pure_mm_viprasol.yml     # two-sided, multi-level + inventory skew
│   └── conf_pingpong_viprasol.yml    # hanging-order ping-pong + strong skew
├── scripts/
│   ├── viprasol_pmm_script.py        # full PMM: dynamic spread, skew, kill-switch
│   └── viprasol_pingpong_script.py   # one-side-at-a-time ping-pong maker
├── docs/assets/logo.png
├── CHANGELOG.md
├── LICENSE
└── README.md
```

## ✅ Local validation

Hummingbot is heavy and not installed in CI, so this repo ships a **structural**
check — the scripts compile and the YAML parses cleanly:

```bash
python -m py_compile scripts/viprasol_pmm_script.py scripts/viprasol_pingpong_script.py
python -c "import yaml; yaml.safe_load(open('conf/conf_pure_mm_viprasol.yml')); yaml.safe_load(open('conf/conf_pingpong_viprasol.yml'))"
```

## 🗺️ Roadmap

- [x] Pure market-making config + script
- [x] Inventory skew (size shifting toward a base target)
- [x] Dynamic, volatility-scaled spreads
- [x] Multi-level quoting
- [x] Order-refresh tolerance + max-order-age expiry
- [x] Session kill-switch
- [x] Ping-pong (one-side-at-a-time) variant
- [ ] Cross-exchange / external price-source quoting
- [ ] Avellaneda–Stoikov reservation-price model
- [ ] Trailing inventory rebalance via market orders
- [ ] Prometheus metrics export

## ❓ FAQ

**Do I need API keys to try this?**
No. The defaults use `binance_paper_trade`, which simulates fills against live
order-book data with no keys and no real funds.

**Config or script — which should I use?**
Use the **config** for a no-code run on Hummingbot's battle-tested
`pure_market_making` engine. Use the **script** when you want to read, tweak, or
extend the exact quoting logic (dynamic spreads, kill-switch, ping-pong) in Python.

**How does the dynamic spread work?**
The script keeps a rolling window of mid prices, computes the population stdev of
tick-to-tick returns (realized volatility), and widens the base spread by
`1 + volatility_sensitivity * realized_vol`, clamped between `min_spread` and
`max_spread`.

**What exactly does the kill-switch do?**
It marks your base+quote portfolio to market each tick. If session PnL falls to
or below `kill_switch_pnl_pct` (default −5%), it latches, cancels all orders, and
stops quoting until you `stop` and restart the strategy.

**Will this make me money?**
There are no guarantees. Market making can lose money in trending or illiquid
markets. Treat this as a learning tool and test thoroughly on paper first.

## 🤝 Contributing

PRs welcome. Keep the scripts aligned with the current `ScriptStrategyBase` API
and keep the config keys in sync with the Hummingbot `pure_market_making`
template. Run the local validation commands above before opening a PR.

## 📬 Contact — Viprasol Tech Private Limited

- Website: [viprasol.com](https://viprasol.com)
- Email: [support@viprasol.com](mailto:support@viprasol.com)
- Telegram: [t.me/viprasol_help](https://t.me/viprasol_help) | WhatsApp: +91 96336 52112
- GitHub: [@Viprasol-Tech](https://github.com/Viprasol-Tech) | [LinkedIn](https://www.linkedin.com/in/viprasol/) | X [@viprasol](https://twitter.com/viprasol)

## License

[MIT](LICENSE) (c) 2025 Viprasol Tech Private Limited
