#!/usr/bin/env python3
"""
Follower — Copy-Trading Signal System for Polymarket.
CLI entry point.
"""

import argparse
import sys

from src.runner import setup_logging, run_continuous, run_once


def main():
    parser = argparse.ArgumentParser(
        description="Follower — Polymarket copy-trading signal system"
    )
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=["run", "once", "weekly", "signals", "traders"],
        help="Command to execute (default: run)",
    )
    parser.add_argument(
        "--force-weekly",
        action="store_true",
        help="Force weekly leaderboard analysis regardless of day",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Polling interval in seconds (overrides config)",
    )

    args = parser.parse_args()
    setup_logging()

    if args.interval:
        from config import settings
        settings.TRADE_POLL_INTERVAL_SECONDS = args.interval

    if args.command == "once":
        result = run_once()
        print(f"\nDone. {result['new_trades']} new trades, "
              f"{result['signals'].get('total', 0)} signals in "
              f"{result['elapsed_seconds']:.1f}s")
    elif args.command == "weekly":
        from src.runner import step_weekly_analysis
        step_weekly_analysis(force=True)
    elif args.command == "signals":
        from src.signals.generator import get_recent_signals
        from src.alerts.logger import display_signals_summary
        signals = get_recent_signals(hours=24)
        display_signals_summary(signals)
    elif args.command == "traders":
        from src.db import get_db
        db = get_db()
        active = list(db["tracked_traders"].rows_where("status = ?", ["active"]))
        print(f"\n{'═'*60}")
        print(f"  📋 Active Tracked Traders ({len(active)})")
        print(f"{'═'*60}")
        for t in active:
            print(f"  {t['user_name']:20} | {t['proxy_wallet'][:12]}... | "
                  f"Score: {t['consistency_score']:.2f} | "
                  f"PnL/Vol: {t['pnl_vol_ratio']:.4f} | "
                  f"Weeks: {t['consecutive_profitable_weeks']}")
        print(f"{'═'*60}\n")
    else:
        # Default: run continuous
        run_continuous()


if __name__ == "__main__":
    main()