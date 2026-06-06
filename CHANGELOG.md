# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2025-06-06

### Added
- **Ping-pong strategy script** (`scripts/viprasol_pingpong_script.py`) — a
  one-side-at-a-time `ScriptStrategyBase` maker that flips between buying and
  selling after each fill, sized by inventory skew.
- **Ping-pong + inventory-skew config** (`conf/conf_pingpong_viprasol.yml`) — a
  second YAML variant using hanging orders, strong inventory skew, optimised
  placement, and a moving-price-band guard.
- **Dynamic, volatility-scaled spreads** in the PMM script — quotes widen with
  realized volatility (rolling stdev of returns), clamped by `min_spread` /
  `max_spread`.
- **Inventory management** in the PMM script — per-side order sizes are skewed
  toward a configurable base-asset target via `inventory_target_base_pct` and
  `inventory_range_multiplier`.
- **Multi-level quoting** in the PMM script — stack `order_levels` orders per
  side at a fixed `order_level_spread` with optional per-level size scaling.
- **Order-refresh tolerance + max-order-age** logic — early-refresh on
  reference-price drift and force-cancel orders older than `max_order_age`.
- **Filled-order delay** cooldown after fills before re-quoting.
- **Session kill-switch** — halts all quoting once session PnL breaches
  `kill_switch_pnl_pct`, with a latch and operator notification.
- **Richer `format_status`** output showing effective spreads, volatility, skew
  factors, session PnL, and kill-switch state.
- **README**: flagship rewrite with feature list, ping-pong diagram, full
  inputs/parameters table, repository layout, roadmap checklist, and FAQ.

### Changed
- `conf/conf_pure_mm_viprasol.yml` now ships a 2-level quoting example
  (`order_levels: 2`, `order_level_spread: 0.30`).
- PMM budget check switched to `all_or_none=False` so multi-level proposals are
  partially placed when balances are tight.
- ASCII-only diagrams and headers across docs and source for portability.

## [0.1.0] - 2025-06-06

### Added
- Initial release: `conf/conf_pure_mm_viprasol.yml` config for Hummingbot's
  built-in `pure_market_making` strategy and a minimal
  `scripts/viprasol_pmm_script.py` `ScriptStrategyBase` example.
- MIT license, `.gitignore`, logo, and README.

[0.2.0]: https://github.com/Viprasol-Tech/hummingbot-strategy/releases/tag/v0.2.0
[0.1.0]: https://github.com/Viprasol-Tech/hummingbot-strategy/releases/tag/v0.1.0
