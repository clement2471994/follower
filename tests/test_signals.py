"""Tests for signal generator module."""

import os
import tempfile
import pytest
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

import sqlite_utils

from src.db import _ensure_schema, get_db
from src.signals.generator import (
    detect_consensus_signals,
    detect_divergence_signals,
    detect_exit_signals,
    detect_conviction_signals,
    _get_trade_stats,
    _compute_net_position,
)


@pytest.fixture(autouse=True)
def isolated_db():
    """Each test gets its own clean database."""
    db_path = os.path.join(tempfile.gettempdir(), f"follower_sig_test_{uuid.uuid4().hex}.db")
    os.environ["DATABASE_PATH"] = db_path
    
    if os.path.exists(db_path):
        os.remove(db_path)
    
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    database = sqlite_utils.Database(db_path)
    _ensure_schema(database)
    
    yield database
    
    try:
        os.remove(db_path)
        for suffix in ["-wal", "-shm"]:
            wal_path = db_path + suffix
            if os.path.exists(wal_path):
                os.remove(wal_path)
    except OSError:
        pass

# Test wallets
WALLET_A = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
WALLET_B = "0xbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
WALLET_C = "0xcccccccccccccccccccccccccccccccccccccccc"

CONDITION_ID = "0xdd22472e000000000000000000000000000000000000000000000000000000"

NOW_MS = int(datetime.now(timezone.utc).timestamp() * 1000)
RECENT_MS = NOW_MS - 60_000  # 1 minute ago
OLD_MS = NOW_MS - 24 * 60 * 60_000  # 24 hours ago


def make_trade(wallet, condition_id, outcome, side, size=500, price=0.50, timestamp=None, title="Test Market", slug="test-market"):
    """Helper to create a trade dict."""
    ts = timestamp or RECENT_MS
    return {
        "proxy_wallet": wallet,
        "transaction_hash": f"0xtx_{wallet[:8]}_{ts}",
        "side": side,
        "asset": "0xasset",
        "condition_id": condition_id,
        "size": size,
        "price": price,
        "timestamp": ts,
        "title": title,
        "slug": slug,
        "event_slug": "test-event",
        "outcome": outcome,
        "outcome_index": 0,
        "name": f"Trader_{wallet[:6]}",
        "pseudonym": f"Trader_{wallet[:6]}",
    }


class TestConsensusSignals:
    def test_no_consensus_with_fewer_than_min_traders(self):
        """Should not generate consensus with < 2 traders."""
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY"),
        ]
        result = detect_consensus_signals(trades, window_minutes=60, min_traders=2)
        assert len(result) == 0

    def test_consensus_with_two_traders_same_outcome(self):
        """Two traders buying same outcome = consensus signal."""
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", title="Test"),
            make_trade(WALLET_B, CONDITION_ID, "Yes", "BUY", title="Test"),
        ]
        result = detect_consensus_signals(trades, window_minutes=60, min_traders=2)
        assert len(result) == 1
        assert result[0]["signal_type"] == "consensus"
        assert result[0]["strength"] == "medium"
        assert result[0]["trader_count"] == 2

    def test_consensus_strong_with_three_traders(self):
        """Three traders buying same outcome = strong consensus."""
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", title="Test"),
            make_trade(WALLET_B, CONDITION_ID, "Yes", "BUY", title="Test"),
            make_trade(WALLET_C, CONDITION_ID, "Yes", "BUY", title="Test"),
        ]
        result = detect_consensus_signals(trades, window_minutes=60, min_traders=2)
        assert len(result) == 1
        assert result[0]["strength"] == "strong"
        assert result[0]["trader_count"] == 3

    def test_no_consensus_with_different_outcomes(self):
        """Traders buying different outcomes = no consensus."""
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", title="Test"),
            make_trade(WALLET_B, CONDITION_ID, "No", "BUY", title="Test"),
        ]
        result = detect_consensus_signals(trades, window_minutes=60, min_traders=2)
        assert len(result) == 0

    def test_consensus_respects_time_window(self):
        """Trades outside time window should not count."""
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", timestamp=RECENT_MS, title="Test"),
            make_trade(WALLET_B, CONDITION_ID, "Yes", "BUY", timestamp=OLD_MS, title="Test"),
        ]
        result = detect_consensus_signals(trades, window_minutes=60, min_traders=2)
        assert len(result) == 0  # WALLET_B trade is too old


class TestDivergenceSignals:
    def test_no_divergence_on_small_trade(self):
        """Small trade relative to avg should not trigger divergence."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=50, price=0.40)
        wallet_avg = {WALLET_A: 200.0}  # avg size is much larger
        result = detect_divergence_signals([trade], wallet_avg)
        assert len(result) == 0

    def test_divergence_on_large_trade(self):
        """Trade >= 2x avg should trigger divergence."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=500, price=0.40)
        wallet_avg = {WALLET_A: 100.0}  # avg is 100, 500 is 5x
        result = detect_divergence_signals([trade], wallet_avg)
        assert len(result) == 1
        assert result[0]["signal_type"] == "divergence"


class TestExitSignals:
    def test_no_exit_on_buy_trade(self):
        """Buy trades should not trigger exit signals."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY")
        result = detect_exit_signals([trade])
        assert len(result) == 0

    def test_no_exit_without_prior_position(self):
        """Sell without prior buys on that market = no exit signal."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "SELL")
        result = detect_exit_signals([trade])
        assert len(result) == 0


class TestConvictionSignals:
    def test_conviction_on_large_trade(self):
        """Large trade relative to avg should trigger conviction."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=500, price=0.50)
        wallet_avg = {WALLET_A: 100.0}
        result = detect_conviction_signals([trade], wallet_avg)
        assert len(result) == 1
        assert result[0]["signal_type"] == "conviction"
        assert result[0]["strength"] == "strong"

    def test_no_conviction_on_normal_trade(self):
        """Normal-sized trade should not trigger conviction."""
        trade = make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=100, price=0.50)
        wallet_avg = {WALLET_A: 100.0}  # exactly avg, ratio = 1.0
        result = detect_conviction_signals([trade], wallet_avg)
        assert len(result) == 0


class TestNetPosition:
    def test_net_position_buy_only(self):
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=500),
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=300),
        ]
        net = _compute_net_position(trades)
        assert net["net_size"] == 800.0
        assert net["outcome_distribution"]["Yes"] == 800.0

    def test_net_position_buy_and_sell(self):
        trades = [
            make_trade(WALLET_A, CONDITION_ID, "Yes", "BUY", size=500),
            make_trade(WALLET_A, CONDITION_ID, "Yes", "SELL", size=200),
        ]
        net = _compute_net_position(trades)
        assert net["outcome_distribution"]["Yes"] == 300.0