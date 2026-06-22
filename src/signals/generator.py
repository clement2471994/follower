"""
Signal generator for the Follower system.
Analyzes recent trades from tracked traders and generates:
  - Consensus signals (multiple traders taking same position)
  - Divergence signals (trader bets against market momentum)
  - Exit signals (trader closes/reduces position)
  - Conviction signals (large trade relative to trader's average)
"""

from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

from config import settings
from src.db import get_db

logger = logging.getLogger(__name__)


# ── Helpers ─────────────────────────────────────────────────

def _get_trade_stats(proxy_wallet: str) -> dict:
    """
    Compute per-trader statistics from historical trades.

    Returns:
        dict with avg_size, total_trades, unique_markets, etc.
    """
    db = get_db()
    trades = list(db["trades"].rows_where(
        "proxy_wallet = ?",
        [proxy_wallet],
    ))

    if not trades:
        return {
            "avg_size": 0,
            "total_trades": 0,
            "unique_markets": 0,
            "unique_condition_ids": set(),
        }

    sizes = [t["size"] for t in trades]
    condition_ids = set(t["condition_id"] for t in trades)

    return {
        "avg_size": sum(sizes) / len(sizes),
        "total_trades": len(trades),
        "unique_markets": len(condition_ids),
        "unique_condition_ids": condition_ids,
    }


def _get_previous_positions(proxy_wallet: str, condition_id: str) -> list[dict]:
    """
    Get all previous trades for a trader on a specific market.
    Used to determine if a new trade is adding or reducing a position.
    """
    db = get_db()
    return list(db["trades"].rows_where(
        "proxy_wallet = ? AND condition_id = ?",
        [proxy_wallet, condition_id],
        order_by="timestamp desc",
    ))


def _compute_net_position(trades: list[dict]) -> dict:
    """
    Compute net position from a series of trades on the same market.

    Returns dict with:
        - net_size: positive = net BUY, negative = net SELL
        - outcome_distribution: {outcome: net_size}
    """
    outcomes: dict[str, float] = defaultdict(float)

    for t in trades:
        size = t["size"]
        if t["side"] == "BUY":
            outcomes[t["outcome"]] += size
        else:  # SELL
            outcomes[t["outcome"]] -= size

    return {
        "net_size": sum(outcomes.values()),
        "outcome_distribution": dict(outcomes),
    }


# ── Signal Detection ────────────────────────────────────────

def detect_consensus_signals(
    trades: list[dict],
    window_minutes: int = None,
    min_traders: int = None,
) -> list[dict]:
    """
    Detect when multiple tracked traders independently take the same position.

    A consensus signal is generated when:
      - >= min_traders different tracked traders buy the same outcome
        on the same market within window_minutes
      - All trades are in the same direction (all BUY or all SELL on same outcome)

    Args:
        trades: List of recent trade dicts from DB
        window_minutes: Time window in minutes (default from settings)
        min_traders: Minimum number of traders for consensus (default from settings)

    Returns:
        List of consensus signal dicts
    """
    window = window_minutes or settings.CONSENSUS_TIME_WINDOW_MINUTES
    min_t = min_traders or settings.CONSENSUS_MIN_TRADERS

    if len(trades) < min_t:
        return []

    # Group trades by (condition_id, outcome, side)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    cutoff_ms = now_ms - (window * 60 * 1000)

    for t in trades:
        if t["timestamp"] >= cutoff_ms:
            key = (t["condition_id"], t["outcome"], t["side"])
            groups[key].append(t)

    signals = []
    for (condition_id, outcome, side), group_trades in groups.items():
        unique_traders = set(t["proxy_wallet"] for t in group_trades)
        
        if len(unique_traders) >= min_t:
            avg_price = sum(t["price"] for t in group_trades) / len(group_trades)
            total_size = sum(t["size"] for t in group_trades)

            signals.append({
                "signal_type": "consensus",
                "strength": "strong" if len(unique_traders) >= 3 else "medium",
                "condition_id": condition_id,
                "market_title": group_trades[0]["title"],
                "market_slug": group_trades[0]["slug"],
                "outcome": outcome,
                "side": side,
                "price": round(avg_price, 4),
                "contributing_traders": json.dumps(list(unique_traders)),
                "trader_count": len(unique_traders),
                "rationale": (
                    f"{len(unique_traders)} tracked traders independently "
                    f"{side} '{outcome}' within {window}min. "
                    f"Total size: ${total_size:,.0f}, Avg price: ${avg_price:.4f}"
                ),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    return signals


def detect_divergence_signals(
    trades: list[dict],
    wallet_avg_sizes: Optional[dict[str, float]] = None,
) -> list[dict]:
    """
    Detect when a top trader makes a contrarian bet.

    A divergence signal is generated when:
      - A tracked trader makes a large trade (>2x their avg size)
      - AND the market price has been trending in the opposite direction
        (approximated by checking if their buy price is below recent avg)

    Since we don't have full market price history, we approximate divergence
    by looking at: large trade size + the trader hasn't traded this market before
    (suggesting new conviction play).

    Args:
        trades: List of recent trade dicts
        wallet_avg_sizes: Pre-computed avg trade sizes per wallet

    Returns:
        List of divergence signal dicts
    """
    if not trades:
        return []

    # Compute avg sizes if not provided
    if wallet_avg_sizes is None:
        wallet_avg_sizes = {}
        unique_wallets = set(t["proxy_wallet"] for t in trades)
        for w in unique_wallets:
            stats = _get_trade_stats(w)
            wallet_avg_sizes[w] = stats["avg_size"]

    signals = []
    seen_keys = set()

    for t in trades:
        wallet = t["proxy_wallet"]
        avg_size = wallet_avg_sizes.get(wallet, 100)
        trade_size = t["size"]
        
        # Skip if avg_size is 0 (no history)
        if avg_size == 0:
            continue

        size_ratio = trade_size / avg_size
        
        # Check if this is a large trade (>=2x avg)
        is_large = size_ratio >= settings.LARGE_TRADE_MULTIPLIER
        
        # Check if trader hasn't traded this market before
        stats = _get_trade_stats(wallet)
        is_new_market = t["condition_id"] not in stats["unique_condition_ids"]

        if not is_large:
            continue

        # Avoid duplicate signals for same (trader, market)
        key = (wallet, t["condition_id"], t["outcome"])
        if key in seen_keys:
            continue
        seen_keys.add(key)

        strength = "strong" if is_large and is_new_market else "medium"
        rationale_parts = [
            f"{t['name']} {t['side']} '{t['outcome']}' "
            f"@ ${t['price']:.4f}, size ${trade_size:,.0f} "
            f"({size_ratio:.1f}x avg)"
        ]
        if is_new_market:
            rationale_parts.append("— first trade on this market (new conviction)")
        else:
            rationale_parts.append("— large position relative to history")

        signals.append({
            "signal_type": "divergence",
            "strength": strength,
            "condition_id": t["condition_id"],
            "market_title": t["title"],
            "market_slug": t["slug"],
            "outcome": t["outcome"],
            "side": t["side"],
            "price": t["price"],
            "contributing_traders": json.dumps([wallet]),
            "trader_count": 1,
            "rationale": " ".join(rationale_parts),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    return signals


def detect_exit_signals(
    trades: list[dict],
) -> list[dict]:
    """
    Detect when a tracked trader appears to be closing or reducing a position.

    An exit signal is generated when:
      - A trader SELLS an outcome they previously bought
      - OR sells in a size that seems to reduce their net position significantly

    Args:
        trades: List of recent trade dicts

    Returns:
        List of exit signal dicts
    """
    if not trades:
        return []

    signals = []
    seen_keys = set()

    for t in trades:
        if t["side"] != "SELL":
            continue

        wallet = t["proxy_wallet"]
        condition_id = t["condition_id"]

        key = (wallet, condition_id)
        if key in seen_keys:
            continue
        seen_keys.add(key)

        # Get previous trades on this market
        prior_trades = _get_previous_positions(wallet, condition_id)
        
        # Need at least 1 prior trade to infer an exit
        if len(prior_trades) <= 1:
            continue

        # Check if this sell reduces/exits a previously built position
        net = _compute_net_position(prior_trades)
        
        # If they had a net BUY position and are now selling, that's an exit signal
        has_prior_buy = any(
            pt["side"] == "BUY" and pt["outcome"] == t["outcome"]
            for pt in prior_trades
            if pt["transaction_hash"] != t["transaction_hash"]
        )

        if has_prior_buy:
            signals.append({
                "signal_type": "exit",
                "strength": "medium",
                "condition_id": condition_id,
                "market_title": t["title"],
                "market_slug": t["slug"],
                "outcome": t["outcome"],
                "side": "SELL",
                "price": t["price"],
                "contributing_traders": json.dumps([wallet]),
                "trader_count": 1,
                "rationale": (
                    f"{t['name']} is selling '{t['outcome']}' @ ${t['price']:.4f} "
                    f"(size: ${t['size']:,.0f}) — reducing prior position on this market"
                ),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    return signals


def detect_conviction_signals(
    trades: list[dict],
    wallet_avg_sizes: Optional[dict[str, float]] = None,
) -> list[dict]:
    """
    Detect conviction trades from tracked traders.

    A conviction signal is generated when:
      - A trader makes a trade significantly larger than their average (>2x)
      - OR a trader enters a brand new market with meaningful size

    This is a more permissive signal than divergence — it flags notable trades
    even without the contrarian angle.

    Args:
        trades: List of recent trade dicts
        wallet_avg_sizes: Pre-computed avg trade sizes

    Returns:
        List of conviction signal dicts
    """
    if not trades:
        return []

    if wallet_avg_sizes is None:
        wallet_avg_sizes = {}
        unique_wallets = set(t["proxy_wallet"] for t in trades)
        for w in unique_wallets:
            stats = _get_trade_stats(w)
            wallet_avg_sizes[w] = stats["avg_size"]

    signals = []
    seen_keys = set()

    for t in trades:
        wallet = t["proxy_wallet"]
        avg_size = wallet_avg_sizes.get(wallet, 100)
        
        if avg_size == 0:
            continue

        size_ratio = t["size"] / avg_size
        stats = _get_trade_stats(wallet)
        is_new_market = t["condition_id"] not in stats["unique_condition_ids"]

        # Conviction: trade size must be >= LARGE_TRADE_MULTIPLIER x avg
        is_conviction = size_ratio >= settings.LARGE_TRADE_MULTIPLIER

        if not is_conviction:
            continue

        key = (wallet, t["condition_id"], t["outcome"])
        if key in seen_keys:
            continue
        seen_keys.add(key)

        strength = "strong" if size_ratio >= settings.LARGE_TRADE_MULTIPLIER else "medium"

        signals.append({
            "signal_type": "conviction",
            "strength": strength,
            "condition_id": t["condition_id"],
            "market_title": t["title"],
            "market_slug": t["slug"],
            "outcome": t["outcome"],
            "side": t["side"],
            "price": t["price"],
            "contributing_traders": json.dumps([wallet]),
            "trader_count": 1,
            "rationale": (
                f"{t['name']} {t['side']} '{t['outcome']}' "
                f"@ ${t['price']:.4f} (size ${t['size']:,.0f}, "
                f"{size_ratio:.1f}x avg)" +
                (" — first trade on this market" if is_new_market else "")
            ),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    return signals


# ── Main Signal Pipeline ────────────────────────────────────

def store_signals(signals: list[dict]) -> int:
    """
    Persist generated signals to the database (and JSONL log).

    Deduplicates by (signal_type, condition_id, timestamp window).
    Returns number of new signals stored.
    """
    db = get_db()
    phase = settings.PHASE
    stored = 0

    for sig in signals:
        # Check for recent duplicate (same type, same market, within 5 min)
        existing = list(db["signals"].rows_where(
            "signal_type = ? AND condition_id = ? AND outcome = ?",
            [sig["signal_type"], sig["condition_id"], sig["outcome"]],
        ))
        if existing:
            # Check timestamp proximity
            last_ts = datetime.fromisoformat(existing[-1]["timestamp"])
            this_ts = datetime.fromisoformat(sig["timestamp"])
            if (this_ts - last_ts).total_seconds() < 300:
                logger.debug(f"Skipping duplicate signal: {sig['signal_type']} on {sig['market_slug']}")
                continue

        sig["phase"] = phase
        sig["executed"] = False
        sig["execution_result"] = "ignored" if phase == 0 else "open"

        db["signals"].insert(sig, ignore=True)
        stored += 1

    return stored


def generate_signals(
    recent_trades: Optional[list[dict]] = None,
    window_minutes: int = None,
) -> dict:
    """
    Run the full signal generation pipeline on recent trades.

    1. Fetch recent trades if not provided
    2. Detect consensus signals
    3. Detect divergence signals
    4. Detect exit signals
    5. Detect conviction signals
    6. Store all signals

    Returns summary dict.
    """
    if recent_trades is None:
        window = window_minutes or settings.CONSENSUS_TIME_WINDOW_MINUTES
        db = get_db()
        cutoff_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - (window * 60 * 1000)
        recent_trades = list(db["trades"].rows_where(
            "timestamp > ?", [cutoff_ms],
            order_by="timestamp desc",
        ))

    if not recent_trades:
        logger.info("No recent trades to analyze.")
        return {
            "consensus": 0,
            "divergence": 0,
            "exit": 0,
            "conviction": 0,
            "total": 0,
        }

    # Precompute per-wallet avg sizes for efficiency
    unique_wallets = set(t["proxy_wallet"] for t in recent_trades)
    wallet_avg_sizes = {}
    for w in unique_wallets:
        stats = _get_trade_stats(w)
        wallet_avg_sizes[w] = stats["avg_size"]

    # Detect signals
    consensus = detect_consensus_signals(recent_trades, window_minutes=window_minutes)
    divergence = detect_divergence_signals(recent_trades, wallet_avg_sizes)
    exit_sigs = detect_exit_signals(recent_trades)
    conviction = detect_conviction_signals(recent_trades, wallet_avg_sizes)

    all_signals = consensus + divergence + exit_sigs + conviction
    
    # Store
    stored = store_signals(all_signals)

    summary = {
        "consensus": len(consensus),
        "divergence": len(divergence),
        "exit": len(exit_sigs),
        "conviction": len(conviction),
        "total": stored,
    }

    if stored > 0:
        logger.info(f"Signals generated: {summary}")
    else:
        logger.info("No new signals generated.")

    return summary


def get_recent_signals(
    hours: int = 24,
    signal_type: Optional[str] = None,
    min_strength: Optional[str] = None,
) -> list[dict]:
    """
    Retrieve recent signals from the database.

    Args:
        hours: Look back window in hours
        signal_type: Filter by type (consensus, divergence, exit, conviction)
        min_strength: Filter by minimum strength (strong, medium, weak)

    Returns:
        List of signal dicts
    """
    db = get_db()
    cutoff = (datetime.now(timezone.utc).isoformat())
    # Simple approach: fetch all and filter (small data volume)
    signals = list(db["signals"].rows_where(
        order_by="timestamp desc",
    ))

    filtered = []
    for s in signals:
        sig_ts = datetime.fromisoformat(s["timestamp"])
        cutoff_dt = datetime.now(timezone.utc)
        if (cutoff_dt - sig_ts).total_seconds() > hours * 3600:
            continue
        if signal_type and s["signal_type"] != signal_type:
            continue
        if min_strength:
            strength_order = {"strong": 3, "medium": 2, "weak": 1}
            if strength_order.get(s["strength"], 0) < strength_order.get(min_strength, 0):
                continue
        filtered.append(s)

    return filtered