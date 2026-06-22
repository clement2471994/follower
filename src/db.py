"""
Database schema and helper functions for the Follower system.
Uses SQLite via sqlite-utils for easy management.
"""

import sqlite_utils
from pathlib import Path

from config.settings import DATABASE_PATH


def get_db() -> sqlite_utils.Database:
    """Return a sqlite-utils Database instance, ensuring tables exist."""
    Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite_utils.Database(DATABASE_PATH)
    _ensure_schema(db)
    return db


def _ensure_schema(db: sqlite_utils.Database):
    """Create tables and indexes if they don't exist."""
    
    # ── Leaderboard Snapshots ───────────────────────────────
    if "leaderboard_snapshots" not in db.table_names():
        db["leaderboard_snapshots"].create({
            "id": int,
            "snapshot_week": str,      # ISO week string, e.g. "2026-W25"
            "category": str,
            "time_period": str,        # DAY, WEEK, MONTH, ALL
            "rank": int,
            "proxy_wallet": str,
            "user_name": str,
            "volume": float,
            "pnl": float,
            "profile_image": str,
            "x_username": str,
            "verified_badge": bool,
            "captured_at": str,        # ISO timestamp
        }, pk="id", if_not_exists=True)
        
        db["leaderboard_snapshots"].create_index(
            ["proxy_wallet", "snapshot_week"],
            if_not_exists=True
        )
        db["leaderboard_snapshots"].create_index(
            ["snapshot_week", "category"],
            if_not_exists=True
        )

    # ── Tracked Traders ─────────────────────────────────────
    if "tracked_traders" not in db.table_names():
        db["tracked_traders"].create({
            "id": int,
            "proxy_wallet": str,
            "user_name": str,
            "category_specialty": str,
            "consistency_score": float,
            "pnl_vol_ratio": float,
            "avg_trade_size": float,
            "trades_per_week": int,
            "consecutive_profitable_weeks": int,
            "first_seen_week": str,
            "last_seen_week": str,
            "status": str,              # active, dropped, paused
            "dropped_reason": str,
            "created_at": str,
            "updated_at": str,
        }, pk="id", if_not_exists=True)
        
        db["tracked_traders"].create_index(
            ["proxy_wallet"], unique=True, if_not_exists=True
        )
        db["tracked_traders"].create_index(
            ["status"], if_not_exists=True
        )

    # ── Trades ──────────────────────────────────────────────
    if "trades" not in db.table_names():
        db["trades"].create({
            "id": int,
            "proxy_wallet": str,
            "transaction_hash": str,
            "side": str,
            "asset": str,
            "condition_id": str,
            "size": float,
            "price": float,
            "timestamp": int,           # Unix ms
            "title": str,
            "slug": str,
            "event_slug": str,
            "outcome": str,
            "outcome_index": int,
            "name": str,
            "pseudonym": str,
            "captured_at": str,         # ISO timestamp when we polled
        }, pk="id", if_not_exists=True)
        
        db["trades"].create_index(
            ["proxy_wallet", "timestamp"], if_not_exists=True
        )
        db["trades"].create_index(
            ["condition_id", "timestamp"], if_not_exists=True
        )
        db["trades"].create_index(
            ["transaction_hash"], unique=True, if_not_exists=True
        )

    # ── Signals ─────────────────────────────────────────────
    if "signals" not in db.table_names():
        db["signals"].create({
            "id": int,
            "signal_type": str,         # consensus, divergence, exit, conviction
            "strength": str,            # strong, medium, weak
            "condition_id": str,
            "market_title": str,
            "market_slug": str,
            "outcome": str,
            "side": str,
            "price": float,
            "contributing_traders": str,  # JSON array of wallet addresses
            "trader_count": int,
            "rationale": str,
            "timestamp": str,           # ISO timestamp
            "phase": int,              # 0=backtest, 1=paper, 2=live
            "executed": bool,           # whether we acted on it
            "execution_result": str,    # win, loss, open, ignored
        }, pk="id", if_not_exists=True)
        
        db["signals"].create_index(
            ["signal_type", "timestamp"], if_not_exists=True
        )
        db["signals"].create_index(
            ["condition_id", "timestamp"], if_not_exists=True
        )

    # ── Paper Portfolio ─────────────────────────────────────
    if "paper_portfolio" not in db.table_names():
        db["paper_portfolio"].create({
            "id": int,
            "signal_id": int,
            "condition_id": str,
            "market_title": str,
            "outcome": str,
            "side": str,
            "entry_price": float,
            "size": float,
            "capital_allocated": float,
            "opened_at": str,
            "closed_at": str,
            "exit_price": float,
            "pnl": float,
            "status": str,              # open, closed_win, closed_loss
        }, pk="id", if_not_exists=True)
        
        db["paper_portfolio"].create_index(
            ["status"], if_not_exists=True
        )

    # ── Weekly Trader Scores ────────────────────────────────
    if "weekly_trader_scores" not in db.table_names():
        db["weekly_trader_scores"].create({
            "id": int,
            "week": str,
            "proxy_wallet": str,
            "user_name": str,
            "category": str,
            "rank": int,
            "volume": float,
            "pnl": float,
            "pnl_vol_ratio": float,
            "trade_count": int,
            "avg_trade_size": float,
            "consistency_score": float,
            "is_followable": bool,
            "created_at": str,
        }, pk="id", if_not_exists=True)
        
        db["weekly_trader_scores"].create_index(
            ["week", "proxy_wallet"], if_not_exists=True
        )