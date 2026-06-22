"""
Alert and logging module for the Follower system.
Handles:
  - JSONL signal logging
  - Rich console output for human-readable summaries
  - Risk management rule checks
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from config import settings

logger = logging.getLogger(__name__)

# Try to import Rich for pretty console output
try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.text import Text
    RICH_AVAILABLE = True
    console = Console()
except ImportError:
    RICH_AVAILABLE = False
    console = None


# ── JSONL Signal Log ────────────────────────────────────────

def log_signal_to_jsonl(signal: dict):
    """Append a signal to the JSONL signals log file."""
    log_path = Path(settings.SIGNALS_LOG_PATH)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(log_path, "a") as f:
        f.write(json.dumps(signal) + "\n")


def log_signals_batch(signals: list[dict]):
    """Log multiple signals to JSONL."""
    for sig in signals:
        log_signal_to_jsonl(sig)


# ── Console Display ─────────────────────────────────────────

_SIGNAL_ICONS = {
    "consensus": "🤝",
    "divergence": "🔀",
    "exit": "🚪",
    "conviction": "💪",
}

_SIGNAL_COLORS = {
    "strong": "green",
    "medium": "yellow",
    "weak": "red",
}

_STRENGTH_STARS = {
    "strong": "★★★",
    "medium": "★★☆",
    "weak": "★☆☆",
}


def display_signal(signal: dict):
    """Display a single signal in a human-readable format."""
    icon = _SIGNAL_ICONS.get(signal["signal_type"], "📊")
    stars = _STRENGTH_STARS.get(signal["strength"], "???")
    
    if RICH_AVAILABLE:
        color = _SIGNAL_COLORS.get(signal["strength"], "white")
        
        title = Text(f"{icon} {signal['signal_type'].upper()} SIGNAL {stars}", style=f"bold {color}")
        
        body_lines = [
            f"Market: {signal['market_title']}",
            f"Outcome: {signal['outcome']} | Side: {signal['side']} | Price: ${signal['price']:.4f}",
            f"Traders: {signal['trader_count']} | Strength: {signal['strength']}",
            f"Rationale: {signal['rationale']}",
            f"Time: {signal['timestamp']}",
        ]
        body = "\n".join(body_lines)
        
        console.print(Panel(body, title=title, border_style=color))
    else:
        print(f"\n{'='*60}")
        print(f"{icon} {signal['signal_type'].upper()} SIGNAL {stars}")
        print(f"  Market:   {signal['market_title']}")
        print(f"  Outcome:  {signal['outcome']} | Side: {signal['side']} | Price: ${signal['price']:.4f}")
        print(f"  Traders:  {signal['trader_count']} | Strength: {signal['strength']}")
        print(f"  Rationale: {signal['rationale']}")
        print(f"  Time:     {signal['timestamp']}")
        print(f"{'='*60}")


def display_signals_summary(signals: list[dict]):
    """Display a summary table of all recent signals."""
    if not signals:
        if RICH_AVAILABLE:
            console.print("[dim]No recent signals found.[/dim]")
        else:
            print("No recent signals found.")
        return

    if RICH_AVAILABLE:
        table = Table(title="📊 Recent Follower Signals")
        table.add_column("Type", style="cyan")
        table.add_column("Strength", style="yellow")
        table.add_column("Market", style="white")
        table.add_column("Outcome", style="green")
        table.add_column("Price", style="blue")
        table.add_column("Traders", style="magenta")
        table.add_column("Time", style="dim")

        for sig in signals:
            icon = _SIGNAL_ICONS.get(sig["signal_type"], "")
            strength_color = _SIGNAL_COLORS.get(sig["strength"], "white")
            table.add_row(
                f"{icon} {sig['signal_type']}",
                f"[{strength_color}]{sig['strength']}[/{strength_color}]",
                sig["market_title"][:40],
                sig["outcome"],
                f"${sig['price']:.4f}",
                str(sig["trader_count"]),
                sig["timestamp"][:19],
            )

        console.print(table)
    else:
        print(f"\n{'═'*70}")
        print(f"  📊 RECENT SIGNALS ({len(signals)} total)")
        print(f"{'═'*70}")
        for sig in signals:
            icon = _SIGNAL_ICONS.get(sig["signal_type"], "📊")
            print(f"  {icon} [{sig['strength']:7}] {sig['signal_type']:12} | "
                  f"{sig['market_title'][:30]:30} | "
                  f"{sig['outcome']:10} | "
                  f"${sig['price']:.4f} | "
                  f"{sig['trader_count']} trader(s)")
        print(f"{'═'*70}")


def display_weekly_summary(summary: dict):
    """Display the weekly leaderboard pipeline summary."""
    if RICH_AVAILABLE:
        table = Table(title="📋 Weekly Leaderboard Pipeline Summary")
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="green")
        
        table.add_row("Week", summary.get("week", "N/A"))
        table.add_row("Leaderboard Entries Saved", str(summary.get("entries_saved", 0)))
        table.add_row("Traders Scored", str(summary.get("traders_scored", 0)))
        table.add_row("Active Tracked Traders", str(summary.get("active_tracked", 0)))
        
        console.print(table)
    else:
        print(f"\n{'─'*50}")
        print(f"  Weekly Pipeline: Week {summary.get('week', 'N/A')}")
        print(f"  Entries Saved:     {summary.get('entries_saved', 0)}")
        print(f"  Traders Scored:    {summary.get('traders_scored', 0)}")
        print(f"  Active Tracked:    {summary.get('active_tracked', 0)}")
        print(f"{'─'*50}")


def display_trade_poll_results(results: list[dict]):
    """Display the results of a trade polling cycle."""
    total = sum(r["new_trades"] for r in results)
    traders_with_activity = [r for r in results if r["new_trades"] > 0]
    
    if RICH_AVAILABLE:
        if traders_with_activity:
            table = Table(title="🔄 Trade Poll Results")
            table.add_column("Trader", style="cyan")
            table.add_column("New Trades", style="green")
            
            for r in traders_with_activity:
                table.add_row(
                    r["wallet"][:12] + "...",
                    str(r["new_trades"]),
                )
            console.print(table)
        
        console.print(f"[dim]Polled {len(results)} trader(s), {total} new trade(s) found.[/dim]")
    else:
        if traders_with_activity:
            print(f"\n  Trade Poll Results:")
            for r in traders_with_activity:
                print(f"    {r['wallet'][:12]}... — {r['new_trades']} new trade(s)")
        print(f"  Polled {len(results)} trader(s), {total} new trade(s) found.")


# ── Risk Management Checks ──────────────────────────────────

def check_risk_rules() -> dict:
    """
    Check current portfolio against risk management rules.

    Returns dict with:
        - violations: list of rule violations
        - stop_triggered: bool, whether trading should stop
    """
    violations = []
    stop_triggered = False

    try:
        from src.db import get_db
        db = get_db()
        
        # Check consecutive losses for each tracked trader
        # (This would require tracking per-trader P&L, simplified for Phase 0)
        
        # Check portfolio drawdown
        positions = list(db["paper_portfolio"].rows_where("status = ?", ["closed_loss"]))
        total_loss = sum(p.get("pnl", 0) for p in positions if p.get("pnl", 0) < 0)
        total_gain = sum(p.get("pnl", 0) for p in positions if p.get("pnl", 0) > 0)
        total_invested = sum(p.get("capital_allocated", 0) for p in positions)
        
        if total_invested > 0:
            drawdown = abs(total_loss) / total_invested
            if drawdown > settings.PORTFOLIO_DRAWDOWN_STOP_PCT:
                violations.append(
                    f"Portfolio drawdown ({drawdown:.1%}) exceeds stop limit "
                    f"({settings.PORTFOLIO_DRAWDOWN_STOP_PCT:.1%})"
                )
                stop_triggered = True

        # Check concurrent positions
        open_positions = list(db["paper_portfolio"].rows_where("status = ?", ["open"]))
        if len(open_positions) > settings.MAX_CONCURRENT_POSITIONS:
            violations.append(
                f"Open positions ({len(open_positions)}) exceeds max "
                f"({settings.MAX_CONCURRENT_POSITIONS})"
            )

    except Exception as e:
        logger.warning(f"Risk check skipped: {e}")

    return {
        "violations": violations,
        "stop_triggered": stop_triggered,
    }


def display_risk_check(risk_result: dict):
    """Display risk check results."""
    if risk_result["stop_triggered"]:
        msg = f"⚠️  STOP TRIGGERED: {'; '.join(risk_result['violations'])}"
        if RICH_AVAILABLE:
            console.print(Panel(msg, border_style="red", title="RISK ALERT"))
        else:
            print(f"\n{'!'*60}")
            print(f"  {msg}")
            print(f"{'!'*60}")
    elif risk_result["violations"]:
        msg = f"⚠️  Warnings: {'; '.join(risk_result['violations'])}"
        if RICH_AVAILABLE:
            console.print(Panel(msg, border_style="yellow", title="RISK WARNING"))
        else:
            print(f"\n  {msg}")