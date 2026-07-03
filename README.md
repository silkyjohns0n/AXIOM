# AXIOM — Continuous Market Data Collection & Validation System

A production-grade, self-recovering data pipeline that continuously records live market microstructure from a financial exchange API, tracks forward-looking hypotheses against real outcomes, and applies rigorous statistical validation — built solo, from zero prior coding experience, over five weeks.

**This project's headline result is that it correctly identified its own trading signals as statistical artifacts before any capital was risked on them.** That is the system working as designed: the pipeline exists to separate real patterns from mirages, and it did — repeatedly, cheaply, on live data.

## What it does

- **Continuous structure recording.** A stateful 30-second polling loop captures live perpetual-futures market state (mark price, full order book, spread, funding rate, liquidation levels) across multiple assets, 24/7, writing a clean append-only time series.
- **Dual-memory architecture.** A rolling in-memory buffer computes context-relative derived signals (z-scores against recent history, realized volatility, drift velocity) that single snapshots structurally cannot produce; a second memory tracks open forward-looking hypotheses across multiple time horizons until resolution.
- **Forward hypothesis tracking.** When a pre-committed signal condition fires, the system opens simulated positions and tracks their full forward trajectory — max adverse excursion, max favorable excursion, accrued funding, net return. 150,000+ completed trajectories logged.
- **Cross-venue data pairing.** Synchronized capture of exchange mark prices against an independent spot reference, enabling lead-lag and market-efficiency measurement.
- **Statistical validation layer.** Wilson confidence intervals, regime-conditioned analysis, temporal out-of-sample splits, and multiple-comparison awareness — the discipline that killed three successive signal families that looked profitable in-sample and decayed to zero out-of-sample.

## Engineering highlights

- Authenticated API integration: RSA-PSS request signing against a production exchange API
- Resilience: pooled persistent HTTP sessions, fast-retry on transient drops, launch guards preventing duplicate processes
- Unattended reliability: multi-day continuous runs, tiny memory footprint, zero-stall cadence after power-management fixes diagnosed from the data itself
- Defensive data handling: quote-aware CSV parsing that recovered a corrupted 4,800-row dataset; schema-first development; append-only logs

## Stack

Python 3.12 · REST APIs · RSA-PSS signing (`cryptography`) · pooled `requests` sessions · CSV time-series pipelines · process management (launchd/caffeinate) · custom statistical analysis

## What this architecture generalizes to

Any "watch a changing system, remember context, alert or record" problem: competitor price monitoring, inventory/uptime tracking with anomaly alerts, automated data collection from authenticated APIs, unattended scheduled pipelines that tell you when something's wrong.

*No credentials, account identifiers, or proprietary data are included in this repository.*
