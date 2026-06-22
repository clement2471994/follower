"""Tests for database module."""

import os
import tempfile
import pytest
from pathlib import Path
import uuid

from src.db import _ensure_schema
import sqlite_utils


@pytest.fixture
def db():
    """Create a fresh test database with a unique name per test."""
    db_path = os.path.join(tempfile.gettempdir(), f"follower_test_{uuid.uuid4().hex}.db")
    os.environ["DATABASE_PATH"] = db_path
    
    # Ensure fresh
    if os.path.exists(db_path):
        os.remove(db_path)
    
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    database = sqlite_utils.Database(db_path)
    _ensure_schema(database)
    
    yield database
    
    # Cleanup
    try:
        os.remove(db_path)
        # Also remove WAL/SHM files if they exist
        for suffix in ["-wal", "-shm"]:
            wal_path = db_path + suffix
            if os.path.exists(wal_path):
                os.remove(wal_path)
    except OSError:
        pass


def test_db_creates_all_tables(db):
    """Verify all expected tables are created."""
    expected_tables = {
        "leaderboard_snapshots",
        "tracked_traders",
        "trades",
        "signals",
        "paper_portfolio",
        "weekly_trader_scores",
    }
    actual_tables = set(db.table_names())
    for table in expected_tables:
        assert table in actual_tables, f"Table '{table}' missing"


def test_db_get_db_returns_same_instance(db):
    """Verify the database is accessible."""
    assert "leaderboard_snapshots" in db.table_names()


def test_insert_and_query_leaderboard_snapshot(db):
    """Test basic insert and query operations."""
    db["leaderboard_snapshots"].insert({
        "snapshot_week": "2026-W25",
        "category": "SPORTS",
        "time_period": "WEEK",
        "rank": 1,
        "proxy_wallet": "0xabc123",
        "user_name": "TestTrader",
        "volume": 50000.0,
        "pnl": 2500.0,
        "profile_image": "",
        "x_username": "",
        "verified_badge": True,
        "captured_at": "2026-06-22T00:00:00",
    })

    rows = list(db["leaderboard_snapshots"].rows_where(
        "proxy_wallet = ?", ["0xabc123"]
    ))
    assert len(rows) == 1
    assert rows[0]["user_name"] == "TestTrader"
    assert rows[0]["pnl"] == 2500.0


def test_trades_unique_transaction_hash(db):
    """Verify trade deduplication by transaction hash."""
    trade = {
        "proxy_wallet": "0xwallet",
        "transaction_hash": "0xtx123",
        "side": "BUY",
        "asset": "0xasset",
        "condition_id": "0xcond",
        "size": 100.0,
        "price": 0.55,
        "timestamp": 1710800000000,
        "title": "Test Market",
        "slug": "test-market",
        "event_slug": "test-event",
        "outcome": "Yes",
        "outcome_index": 0,
        "name": "Trader",
        "pseudonym": "Trader",
        "captured_at": "2026-06-22T00:00:00",
    }
    db["trades"].insert(trade, ignore=True)
    db["trades"].insert(trade, ignore=True)  # Duplicate should be ignored

    rows = list(db["trades"].rows_where("transaction_hash = ?", ["0xtx123"]))
    assert len(rows) == 1


def test_tracked_traders_status_filter(db):
    """Test filtering tracked traders by status."""
    db["tracked_traders"].insert({
        "proxy_wallet": "0x1",
        "user_name": "ActiveTrader",
        "category_specialty": "SPORTS",
        "consistency_score": 0.85,
        "pnl_vol_ratio": 0.08,
        "avg_trade_size": 200.0,
        "trades_per_week": 15,
        "consecutive_profitable_weeks": 3,
        "first_seen_week": "2026-W22",
        "last_seen_week": "2026-W25",
        "status": "active",
        "dropped_reason": "",
        "created_at": "2026-06-01T00:00:00",
        "updated_at": "2026-06-22T00:00:00",
    }, ignore=True)

    db["tracked_traders"].insert({
        "proxy_wallet": "0x2",
        "user_name": "DroppedTrader",
        "category_specialty": "CRYPTO",
        "consistency_score": 0.30,
        "pnl_vol_ratio": 0.02,
        "avg_trade_size": 100.0,
        "trades_per_week": 3,
        "consecutive_profitable_weeks": 0,
        "first_seen_week": "2026-W24",
        "last_seen_week": "2026-W24",
        "status": "dropped",
        "dropped_reason": "Low volume",
        "created_at": "2026-06-15T00:00:00",
        "updated_at": "2026-06-22T00:00:00",
    }, ignore=True)

    active = list(db["tracked_traders"].rows_where("status = ?", ["active"]))
    assert len(active) == 1
    assert active[0]["user_name"] == "ActiveTrader"