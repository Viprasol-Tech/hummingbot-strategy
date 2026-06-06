<p align="center">
  <img src="docs/assets/logo.png" width="120" alt="Viprasol Tech logo">
</p>

<h1 align="center">Hummingbot Strategy — Pure Market Making</h1>

<p align="center">
  <strong>A ready-to-run Hummingbot pure market-making config and script — quote both sides of the book at a fixed spread.</strong><br>
  Drop the config and script into your Hummingbot install, point it at a paper-trade connector, and start making markets.
</p>

<p align="center">
  <em>Built and maintained by <a href="https://viprasol.com">Viprasol Tech</a> — Fintech Experts. Full-Stack Builders.</em>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Viprasol-Tech/hummingbot-strategy?style=flat-square&color=blue" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/Hummingbot-strategy-2EB5A6?style=flat-square" alt="Hummingbot">
  <img src="https://img.shields.io/badge/python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white" alt="Python">
  <a href="https://t.me/viprasol_help"><img src="https://img.shields.io/badge/Telegram-support-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram"></a>
  <a href="https://github.com/Viprasol-Tech/hummingbot-strategy/stargazers"><img src="https://img.shields.io/github/stars/Viprasol-Tech/hummingbot-strategy?style=flat-square&logo=github" alt="Stars"></a>
</p>

---

> ## ⚠️ Disclaimer
> This software is for **educational purposes only** and is **not financial advice**. Market making exposes you to **inventory risk** and **adverse selection** — you can lose money even with a "neutral" strategy. Backtests and paper-trade results are **not** indicative of live performance. Always start on a **paper-trade connector**, comply with each exchange's terms and your local laws, and **use at your own risk** — Viprasol Tech assumes no responsibility for your trading results.

---

## ✨ What's inside

- ⚙️ **`conf/conf_pure_mm_viprasol.yml`** — a complete, commented config for Hummingbot's built-in `pure_market_making` strategy (exchange, market, bid/ask spreads, order amount, refresh time, inventory skew, risk guards).
- 🐍 **`scripts/viprasol_pmm_script.py`** — the same idea expressed as a Hummingbot `ScriptStrategyBase`. On each refresh it reads the mid price, proposes a bid below and an ask above at the configured spread, budget-checks against your balances, and replaces live orders.
- 🧾 **Both paths documented** — use the no-code config *or* the script, whichever fits your workflow.

## 📦 How pure market making works

```
            ask = mid * (1 + ask_spread)   ◀── you SELL here
   ────────────────────────────────────────
            mid price (from order book)
   ────────────────────────────────────────
            bid = mid * (1 - bid_spread)   ◀── you BUY here
```

The bot continuously quotes both sides. When the market trades through one of
your quotes you earn the spread; the `order_refresh_time` re-centres the quotes
on the latest mid price so they track the market.

## 🚀 Quickstart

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

### 2a. Run the strategy via the YAML config

```bash
# Copy the config into your Hummingbot conf folder:
cp conf/conf_pure_mm_viprasol.yml /path/to/hummingbot/conf/

# In the Hummingbot client:
>>> import conf_pure_mm_viprasol
>>> start
```

### 2b. Or run it as a script

```bash
# Copy the script into Hummingbot's scripts folder:
cp scripts/viprasol_pmm_script.py /path/to/hummingbot/scripts/

# In the Hummingbot client:
>>> start --script viprasol_pmm_script.py

# Check live status at any time:
>>> status
```

Both default to the `binance_paper_trade` connector and `BTC-USDT`, so you can run
them with **no API keys and no real funds**. Edit the connector, pair, spreads,
and `order_amount` to suit your market before going live.

## 🔧 Key parameters

| Parameter            | Config key            | Script attribute      | Default               |
| -------------------- | --------------------- | --------------------- | --------------------- |
| Exchange             | `exchange`            | `exchange`            | `binance_paper_trade` |
| Trading pair         | `market`              | `trading_pair`        | `BTC-USDT`            |
| Bid half-spread      | `bid_spread` (%)      | `bid_spread` (frac)   | 0.50% / `0.005`       |
| Ask half-spread      | `ask_spread` (%)      | `ask_spread` (frac)   | 0.50% / `0.005`       |
| Order size (base)    | `order_amount`        | `order_amount`        | `0.01`                |
| Refresh interval (s) | `order_refresh_time`  | `order_refresh_time`  | `30`                  |

## ✅ Local validation

Hummingbot is heavy and not installed in CI, so this repo ships a **structural**
check — the script compiles and the YAML parses cleanly:

```bash
python -m py_compile scripts/viprasol_pmm_script.py
python -c "import yaml; yaml.safe_load(open('conf/conf_pure_mm_viprasol.yml'))"
```

## 🤝 Contributing

PRs welcome. Keep the script aligned with the current `ScriptStrategyBase` API and
keep the config keys in sync with the Hummingbot `pure_market_making` template.

## 📬 Contact — Viprasol Tech Private Limited

- Website: [viprasol.com](https://viprasol.com)
- Email: [support@viprasol.com](mailto:support@viprasol.com)
- Telegram: [t.me/viprasol_help](https://t.me/viprasol_help) | WhatsApp: +91 96336 52112
- GitHub: [@Viprasol-Tech](https://github.com/Viprasol-Tech) | [LinkedIn](https://www.linkedin.com/in/viprasol/) | X [@viprasol](https://twitter.com/viprasol)

## License

[MIT](LICENSE) (c) 2025 Viprasol Tech Private Limited
