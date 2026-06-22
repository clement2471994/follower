"""
Main orchestrator for the Follower system.
Runs the full pipeline:
  1. Weekly leaderboard analysis (Sundays)
  2. Continuous trade polling (every N seconds)
  3. Signal generation after each poll cycle
  4. Alert display
  5. Risk management checks
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from datetime import datetime, timezone

from config import settings
from src.leaderboard.poller import run_weekly_pipeline, get_current_iso_week
from src.monitor.trade_poller import poll_all_tracked_traders
from src.signals.generator import generate_signals, get_recent_signals
from src.alerts.logger import (
    display_signals_summary,
    display_trade_poll_results,
    display_weekly_summary,
    display_risk_check,
    check_risk_rules,
    log_signal_to_jsonl,
)

# ── Logging Setup ──────────────────────────────────────────

def setup_logging():
    """Configure logging for the entire system."""
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
    
    # Ensure logs directory exists
    import os
    from pathlib import Path
    Path("logs").mkdir(parents=True, exist_ok=True)
    
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("logs/follower.log"),
        ],
    )


# ── Shutdown Handler ────────────────────────────────────────

_shutdown_requested = False


def handle_shutdown(signum, frame):
    global _shutdown_requested
    logging.getLogger(__name__).info("Shutdown requested. Finishing current cycle...")
    _shutdown_requested = True


signal.signal(signal.SIGINT, handle_shutdown)
signal.signal(signal.SIGTERM, handle_shutdown)


# ── Pipeline Steps ──────────────────────────────────────────

def step_weekly_analysis(force: bool = False) -> dict | None:
    """
    Run the weekly leaderboard analysis if it's Sunday (or forced).
    Returns summary dict or None if not run.
    """
    if not force:
        # Check if today is the configured polling day
        now = datetime.now(timezone.utc)
        current_day = now.strftime("%a").upper()
        target_day = settings.LEADERBOARD_POLL_DAY.upper()[:3]
        
        if current_day != target_day:
            return None

    logger = logging.getLogger(__name__)
    logger.info("Running weekly leaderboard analysis...")
    summary = run_weekly_pipeline()
    display_weekly_summary(summary)
    return summary


def step_poll_trades() -> list[dict]:
    """Poll for new trades from all tracked traders."""
    logger = logging.getLogger(__name__)
    results = poll_all_tracked_traders()
    display_trade_poll_results(results)
    return results


def step_generate_signals() -> dict:
    """Generate signals from recent trades."""
    summary = generate_signals()
    
    # Display any new signals
    recent = get_recent_signals(hours=1)
    if recent:
        display_signals_summary(recent)
        # Also log strong signals individually
        for sig in recent:
            if sig["strength"] == "strong":
                log_signal_to_jsonl(sig)
    
    return summary


def step_risk_check() -> dict:
    """Run risk management checks."""
    result = check_risk_rules()
    if result["violations"]:
        display_risk_check(result)
    return result


# ── Main Loop ───────────────────────────────────────────────

def run_once():
    """Execute one complete polling cycle."""
    logger = logging.getLogger(__name__)
    cycle_start = datetime.now(timezone.utc)
    logger.info("=" * 60)
    logger.info(f"Cycle started at {cycle_start.isoformat()}")
    logger.info(f"Phase: {settings.PHASE} | Dry Run: {settings.DRY_RUN}")
    
    # Step 1: Weekly analysis (only runs on configured day)
    step_weekly_analysis()

    # Step 2: Poll trades
    poll_results = step_poll_trades()
    total_new_trades = sum(r["new_trades"] for r in poll_results)

    # Step 3: Generate signals (only if there are new trades)
    signal_summary = {"total": 0}
    if total_new_trades > 0:
        signal_summary = step_generate_signals()
    else:
        logger.info("No new trades to analyze.")
    
    # Step 4: Risk check
    step_risk_check()
    
    cycle_end = datetime.now(timezone.utc)
    elapsed = (cycle_end - cycle_start).total_seconds()
    logger.info(f"Cycle complete in {elapsed:.1f}s. "
                f"New trades: {total_new_trades}, "
                f"Signals: {signal_summary.get('total', 0)}")
    
    return {
        "new_trades": total_new_trades,
        "signals": signal_summary,
        "elapsed_seconds": elapsed,
    }


def run_continuous():
    """Run the Follower system in continuous polling mode."""
    logger = logging.getLogger(__name__)
    interval = settings.TRADE_POLL_INTERVAL_SECONDS
    
    logger.info("=" * 60)
    logger.info("  FOLLOWER — Copy-Trading Signal System")
    logger.info("=" * 60)
    logger.info(f"Phase: {settings.PHASE} ({'DRY RUN' if settings.DRY_RUN else 'LIVE'})")
    logger.info(f"Poll interval: {interval}s")
    logger.info(f"Weekly analysis day: {settings.LEADERBOARD_POLL_DAY}")
    logger.info(f"Tracking up to {settings.MAX_SIMULTANEOUS_TRADERS} traders")
    logger.info(f"Max capital per trade: ${settings.MAX_CAPITAL_PER_TRADE}")
    logger.info("-" * 60)
    
    cycle = 0
    while not _shutdown_requested:
        cycle += 1
        try:
            run_once()
        except Exception as e:
            logger.error(f"Cycle {cycle} failed: {e}", exc_info=True)
        
        if _shutdown_requested:
            break
        
        logger.info(f"Waiting {interval}s until next cycle...")
        # Sleep in 1-second increments to check shutdown flag
        for _ in range(interval):
            if _shutdown_requested:
                break
            time.sleep(1)
    
    logger.info(f"Follower shut down after {cycle} cycles.")