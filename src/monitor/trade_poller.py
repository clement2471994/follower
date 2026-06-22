"""
Real-time trade monitor for tracked traders.
Polls the Polymarket Trades API every N seconds and stores new trades.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import requests

from config import settings
from src.db import get_db

logger = logging.getLogger(__name__)


def fetch_trades_for_user(
    proxy_wallet: str,
    limit: int = 25,
    offset: int = 0,
    taker_only: bool = True,
) -> list[dict]:
    """
    Fetch recent trades for a single user from Polymarket Trades API.

    Args:
        proxy_wallet: The trader's proxy wallet address
        limit: Max number of trades to fetch (default 25)
        offset: Pagination offset
        taker_only: Only fetch taker trades (default True)

    Returns:
        List of trade dicts
    """
    url = f"{settings.POLYMARKET_BASE_URL}/trades"
    params = {
        "user": proxy_wallet,
        "limit": limit,
        "offset": offset,
        "takerOnly": str(taker_only).lower(),
    }

    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else []
    except requests.RequestException as e:
        logger.error(f"Trade fetch failed for {proxy_wallet[:10]}...: {e}")
        return []


def fetch_trades_since(
    proxy_wallet: str,
    since_timestamp_ms: int,
    limit: int = 25,
) -> list[dict]:
    """
    Fetch trades for a user that occurred after a given timestamp.

    The API doesn't support a 'since' parameter directly, so we fetch
    recent trades and filter by timestamp client-side.

    Args:
        proxy_wallet: Trader's proxy wallet
        since_timestamp_ms: Unix timestamp in milliseconds
        limit: Max trades to fetch

    Returns:
        List of new trades since the given timestamp
    """
    all_trades = fetch_trades_for_user(proxy_wallet, limit=limit)
    new_trades = [
        t for t in all_trades
        if int(t.get("timestamp", 0)) > since_timestamp_ms
    ]
    return new_trades


def get_last_seen_timestamp(proxy_wallet: str) -> int:
    """
    Get the timestamp of the most recent trade we've captured for a trader.

    Returns 0 if no trades have been captured yet (fetch all available).
    """
    db = get_db()
    rows = list(db["trades"].rows_where(
        "proxy_wallet = ?",
        [proxy_wallet],
        order_by="timestamp desc",
        limit=1,
    ))
    if rows:
        return int(rows[0]["timestamp"])
    return 0


def store_trades(trades: list[dict]) -> int:
    """
    Persist fetched trades to the database.

    Returns number of new trades stored (deduplicated by tx hash).
    """
    db = get_db()
    captured_at = datetime.now(timezone.utc).isoformat()
    stored = 0

    for t in trades:
        try:
            db["trades"].insert({
                "proxy_wallet": t.get("proxyWallet", ""),
                "transaction_hash": t.get("transactionHash", ""),
                "side": t.get("side", ""),
                "asset": t.get("asset", ""),
                "condition_id": t.get("conditionId", ""),
                "size": float(t.get("size", 0)),
                "price": float(t.get("price", 0)),
                "timestamp": int(t.get("timestamp", 0)),
                "title": t.get("title", ""),
                "slug": t.get("slug", ""),
                "event_slug": t.get("eventSlug", ""),
                "outcome": t.get("outcome", ""),
                "outcome_index": int(t.get("outcomeIndex", 0)),
                "name": t.get("name", ""),
                "pseudonym": t.get("pseudonym", ""),
                "captured_at": captured_at,
            }, ignore=True)  # ignore=True skips on unique constraint violation (tx hash)
            stored += 1
        except Exception as e:
            logger.debug(f"Trade storage skipped (likely duplicate): {e}")

    return stored


def poll_trades_for_trader(proxy_wallet: str) -> dict:
    """
    Poll for new trades from a single tracked trader.

    Returns dict with poll results:
        - wallet: trader address
        - new_trades: count of new trades found
        - latest_timestamp: most recent trade timestamp seen
    """
    last_ts = get_last_seen_timestamp(proxy_wallet)
    
    # Fetch trades (use larger limit on first poll to backfill)
    limit = 100 if last_ts == 0 else 25
    trades = fetch_trades_for_user(proxy_wallet, limit=limit)
    
    new_trades = [t for t in trades if int(t.get("timestamp", 0)) > last_ts]
    stored = store_trades(new_trades)

    latest_ts = last_ts
    for t in new_trades:
        latest_ts = max(latest_ts, int(t.get("timestamp", 0)))

    if stored > 0:
        logger.info(
            f"  Trader {proxy_wallet[:10]}...: {stored} new trade(s), "
            f"latest ts={latest_ts}"
        )

    return {
        "wallet": proxy_wallet,
        "new_trades": stored,
        "latest_timestamp": latest_ts,
    }


def poll_all_tracked_traders(
    wallets: Optional[list[str]] = None,
) -> list[dict]:
    """
    Poll for new trades from all active tracked traders.

    Args:
        wallets: Optional list of wallet addresses to poll.
                 If None, fetches all active traders from DB.

    Returns:
        List of poll result dicts per trader.
    """
    if wallets is None:
        db = get_db()
        active = list(db["tracked_traders"].rows_where("status = ?", ["active"]))
        wallets = [t["proxy_wallet"] for t in active]

    if not wallets:
        logger.info("No tracked traders to poll.")
        return []

    # Respect MAX_SIMULTANEOUS_TRADERS limit (sort by consistency_score desc)
    db = get_db()
    active_traders = list(db["tracked_traders"].rows_where(
        "status = ?", ["active"],
        order_by="consistency_score desc",
        limit=settings.MAX_SIMULTANEOUS_TRADERS,
    ))
    wallets = [t["proxy_wallet"] for t in active_traders]

    logger.info(f"Polling {len(wallets)} tracked trader(s) for new trades...")
    
    results = []
    for wallet in wallets:
        result = poll_trades_for_trader(wallet)
        results.append(result)

    total_new = sum(r["new_trades"] for r in results)
    logger.info(f"Poll complete: {total_new} new trade(s) across {len(wallets)} trader(s)")
    return results


def get_recent_trades_since(
    minutes: int = 60,
    wallets: Optional[list[str]] = None,
) -> list[dict]:
    """
    Get all recent trades from tracked traders within the last N minutes.

    Useful for signal generation that needs a time window.
    """
    db = get_db()
    cutoff_ms = int(datetime.now(timezone.utc).timestamp() * 1000) - (minutes * 60 * 1000)

    if wallets:
        # Build query with multiple wallet conditions
        placeholders = ",".join(["?" for _ in wallets])
        sql = f"SELECT * FROM trades WHERE proxy_wallet IN ({placeholders}) AND timestamp > ? ORDER BY timestamp DESC"
        params = wallets + [cutoff_ms]
        return list(db.query(sql, params))
    else:
        return list(db["trades"].rows_where(
            "timestamp > ?",
            [cutoff_ms],
            order_by="timestamp desc",
        ))