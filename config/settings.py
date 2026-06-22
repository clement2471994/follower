"""
Follower configuration settings.
Loads from environment variables with sensible defaults.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# ── Polymarket API ──────────────────────────────────────────
POLYMARKET_BASE_URL = os.getenv(
    "POLYMARKET_BASE_URL",
    "https://data-api.polymarket.com"
)

# ── Polling Configuration ───────────────────────────────────
LEADERBOARD_POLL_DAY = os.getenv("LEADERBOARD_POLL_DAY", "SUN")  # Day of week (MON-SUN)
LEADERBOARD_POLL_HOUR = int(os.getenv("LEADERBOARD_POLL_HOUR", "0"))  # UTC hour
TRADE_POLL_INTERVAL_SECONDS = int(os.getenv("TRADE_POLL_INTERVAL_SECONDS", "45"))

# ── Leaderboard Parameters ──────────────────────────────────
LEADERBOARD_CATEGORIES = [
    "SPORTS",
    "POLITICS",
    "CRYPTO",
    "CULTURE",
]
LEADERBOARD_LIMIT = int(os.getenv("LEADERBOARD_LIMIT", "25"))
LEADERBOARD_TIME_PERIOD = os.getenv("LEADERBOARD_TIME_PERIOD", "WEEK")

# ── Trader Filtering ────────────────────────────────────────
MIN_CONSECUTIVE_WEEKLY_APPEARANCES = int(os.getenv("MIN_CONSECUTIVE_WEEKLY_APPEARANCES", "2"))
MIN_PNL_VOLUME_RATIO = float(os.getenv("MIN_PNL_VOLUME_RATIO", "0.05"))
MIN_TRADES_PER_WEEK = int(os.getenv("MIN_TRADES_PER_WEEK", "5"))
MAX_TRADES_PER_WEEK = int(os.getenv("MAX_TRADES_PER_WEEK", "50"))
MIN_AVG_TRADE_SIZE = float(os.getenv("MIN_AVG_TRADE_SIZE", "50"))
MAX_AVG_TRADE_SIZE = float(os.getenv("MAX_AVG_TRADE_SIZE", "5000"))

# ── Signal Configuration ────────────────────────────────────
CONSENSUS_MIN_TRADERS = int(os.getenv("CONSENSUS_MIN_TRADERS", "2"))
CONSENSUS_TIME_WINDOW_MINUTES = int(os.getenv("CONSENSUS_TIME_WINDOW_MINUTES", "240"))
LARGE_TRADE_MULTIPLIER = float(os.getenv("LARGE_TRADE_MULTIPLIER", "2.0"))

# ── Risk Management ─────────────────────────────────────────
MAX_CAPITAL_PER_TRADE = float(os.getenv("MAX_CAPITAL_PER_TRADE", "10.0"))
MAX_SIMULTANEOUS_TRADERS = int(os.getenv("MAX_SIMULTANEOUS_TRADERS", "3"))
MAX_CONCURRENT_POSITIONS = int(os.getenv("MAX_CONCURRENT_POSITIONS", "3"))
CONSECUTIVE_LOSSES_BEFORE_DROP = int(os.getenv("CONSECUTIVE_LOSSES_BEFORE_DROP", "3"))
PORTFOLIO_DRAWDOWN_STOP_PCT = float(os.getenv("PORTFOLIO_DRAWDOWN_STOP_PCT", "0.20"))

# ── Database ─────────────────────────────────────────────────
DATABASE_PATH = os.getenv(
    "DATABASE_PATH",
    str(PROJECT_ROOT / "data" / "follower.db")
)

# ── Logging ─────────────────────────────────────────────────
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
SIGNALS_LOG_PATH = os.getenv(
    "SIGNALS_LOG_PATH",
    str(PROJECT_ROOT / "logs" / "signals.jsonl")
)

# ── Phase / Mode ────────────────────────────────────────────
PHASE = int(os.getenv("PHASE", "0"))  # 0=backtest, 1=paper, 2=live
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"