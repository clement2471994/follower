"""
Polymarket leaderboard poller.
Fetches leaderboard data per category and cross-references with prior weeks
to identify consistently profitable traders.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

from config import settings
from src.db import get_db

logger = logging.getLogger(__name__)


def get_current_iso_week() -> str:
    """Return current ISO week string, e.g. '2026-W25'."""
    now = datetime.now(timezone.utc)
    iso_year, iso_week, _ = now.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def get_previous_iso_week() -> str:
    """Return previous ISO week string."""
    now = datetime.now(timezone.utc)
    last_week = now - timedelta(weeks=1)
    iso_year, iso_week, _ = last_week.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def fetch_leaderboard(
    category: str = "OVERALL",
    time_period: str = "WEEK",
    order_by: str = "PNL",
    limit: int = 25,
    offset: int = 0,
) -> list[dict]:
    """
    Fetch leaderboard data from Polymarket API.

    Returns list of raw leaderboard entries.
    """
    url = f"{settings.POLYMARKET_BASE_URL}/v1/leaderboard"
    params = {
        "category": category,
        "timePeriod": time_period,
        "orderBy": order_by,
        "limit": limit,
        "offset": offset,
    }

    logger.info(f"Fetching leaderboard: category={category}, period={time_period}")
    
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        logger.info(f"  → Got {len(data)} entries")
        return data
    except requests.RequestException as e:
        logger.error(f"Leaderboard fetch failed for {category}: {e}")
        return []


def fetch_all_categories(
    categories: Optional[list[str]] = None,
    time_period: str = None,
    limit: int = None,
) -> dict[str, list[dict]]:
    """
    Fetch leaderboard for all specified categories.

    Returns dict mapping category -> list of entries.
    """
    cats = categories or settings.LEADERBOARD_CATEGORIES
    period = time_period or settings.LEADERBOARD_TIME_PERIOD
    lim = limit or settings.LEADERBOARD_LIMIT

    results = {}
    for cat in cats:
        entries = fetch_leaderboard(
            category=cat,
            time_period=period,
            limit=lim,
        )
        results[cat] = entries
    return results


def snapshot_leaderboard(
    categories: Optional[list[str]] = None,
    week: Optional[str] = None,
) -> int:
    """
    Fetch leaderboard data and persist to database.

    Returns number of entries saved.
    """
    db = get_db()
    week_str = week or get_current_iso_week()
    captured_at = datetime.now(timezone.utc).isoformat()
    categories_data = fetch_all_categories(categories=categories)

    total_saved = 0
    for category, entries in categories_data.items():
        for entry in entries:
            db["leaderboard_snapshots"].insert({
                "snapshot_week": week_str,
                "category": category,
                "time_period": settings.LEADERBOARD_TIME_PERIOD,
                "rank": int(entry.get("rank", 0)),
                "proxy_wallet": entry.get("proxyWallet", ""),
                "user_name": entry.get("userName", ""),
                "volume": float(entry.get("vol", 0)),
                "pnl": float(entry.get("pnl", 0)),
                "profile_image": entry.get("profileImage", ""),
                "x_username": entry.get("xUsername", ""),
                "verified_badge": bool(entry.get("verifiedBadge", False)),
                "captured_at": captured_at,
            }, ignore=True)
            total_saved += 1

    logger.info(f"Snapshot complete: {total_saved} entries across {len(categories_data)} categories (week {week_str})")
    return total_saved


def compute_weekly_trader_scores(week: Optional[str] = None) -> list[dict]:
    """
    Score traders from the current week's leaderboard snapshot.

    For each trader across all categories, compute:
      - pnl_vol_ratio
      - consistency (have they appeared in prior weeks?)
      - trade_count (estimated from Trades API, placeholder for now)
      - avg_trade_size (placeholder)

    Returns list of scored trader dicts.
    """
    db = get_db()
    week_str = week or get_current_iso_week()
    
    # Get current week's leaderboard
    rows = list(db["leaderboard_snapshots"].rows_where(
        "snapshot_week = ?", [week_str]
    ))

    if not rows:
        logger.warning(f"No leaderboard data for week {week_str}")
        return []

    # Group by wallet address (a trader may appear in multiple categories)
    traders: dict[str, dict] = {}
    for row in rows:
        wallet = row["proxy_wallet"]
        if wallet not in traders:
            traders[wallet] = {
                "proxy_wallet": wallet,
                "user_name": row["user_name"],
                "categories": [],
                "best_rank": 999,
                "total_volume": 0.0,
                "total_pnl": 0.0,
                "verified_badge": row["verified_badge"],
            }
        t = traders[wallet]
        t["categories"].append(row["category"])
        t["best_rank"] = min(t["best_rank"], row["rank"])
        t["total_volume"] += row["volume"]
        t["total_pnl"] += row["pnl"]
        t["verified_badge"] = t["verified_badge"] or row["verified_badge"]

    # Compute scores
    previous_week = get_previous_iso_week()
    scored = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for wallet, t in traders.items():
        pnl_vol_ratio = t["total_pnl"] / max(t["total_volume"], 1.0)
        
        # Check prior week appearance
        prior_rows = list(db["leaderboard_snapshots"].rows_where(
            "proxy_wallet = ? AND snapshot_week = ?",
            [wallet, previous_week]
        ))
        
        # Count total prior weekly appearances
        all_prior = list(db["leaderboard_snapshots"].rows_where(
            "proxy_wallet = ? AND snapshot_week < ?",
            [wallet, week_str]
        ))
        prior_weeks = set(r["snapshot_week"] for r in all_prior)
        
        # Consistency score: 0-1 based on consecutive weeks appearing
        appeared_last_week = len(prior_rows) > 0
        total_prior_weeks = len(prior_weeks)
        consistency_score = min(total_prior_weeks / 4.0, 1.0)  # max at 4+ weeks

        # Determine if followable based on filters
        is_followable = (
            pnl_vol_ratio >= settings.MIN_PNL_VOLUME_RATIO
            and total_prior_weeks + 1 >= settings.MIN_CONSECUTIVE_WEEKLY_APPEARANCES
        )

        # Trade count and avg trade size are placeholders (need Trades API)
        # For now, estimate from volume assuming avg $200 per trade
        estimated_trade_count = max(1, int(t["total_volume"] / 200))
        estimated_avg_size = t["total_volume"] / max(estimated_trade_count, 1)

        trader_score = {
            "week": week_str,
            "proxy_wallet": wallet,
            "user_name": t["user_name"],
            "category": t["categories"][0] if len(t["categories"]) == 1 else "MULTI",
            "rank": t["best_rank"],
            "volume": t["total_volume"],
            "pnl": t["total_pnl"],
            "pnl_vol_ratio": round(pnl_vol_ratio, 4),
            "trade_count": estimated_trade_count,
            "avg_trade_size": round(estimated_avg_size, 2),
            "consistency_score": round(consistency_score, 2),
            "is_followable": is_followable,
            "created_at": now_iso,
        }
        scored.append(trader_score)

        # Persist to weekly_trader_scores table
        db["weekly_trader_scores"].insert(trader_score, ignore=True)

    # Also update tracked_traders table for followable traders
    for s in scored:
        if s["is_followable"]:
            existing = list(db["tracked_traders"].rows_where(
                "proxy_wallet = ?", [s["proxy_wallet"]]
            ))
            if existing:
                # Update existing trader
                db["tracked_traders"].update(
                    s["proxy_wallet"],
                    {
                        "last_seen_week": week_str,
                        "consistency_score": s["consistency_score"],
                        "pnl_vol_ratio": s["pnl_vol_ratio"],
                        "avg_trade_size": s["avg_trade_size"],
                        "trades_per_week": s["trade_count"],
                        "status": "active",
                        "updated_at": now_iso,
                    },
                    column="proxy_wallet",
                )
            else:
                # New tracked trader
                db["tracked_traders"].insert({
                    "proxy_wallet": s["proxy_wallet"],
                    "user_name": s["user_name"],
                    "category_specialty": s["category"],
                    "consistency_score": s["consistency_score"],
                    "pnl_vol_ratio": s["pnl_vol_ratio"],
                    "avg_trade_size": s["avg_trade_size"],
                    "trades_per_week": s["trade_count"],
                    "consecutive_profitable_weeks": 1,
                    "first_seen_week": week_str,
                    "last_seen_week": week_str,
                    "status": "active",
                    "dropped_reason": "",
                    "created_at": now_iso,
                    "updated_at": now_iso,
                }, ignore=True)

    # Sort by score: followable first, then by rank
    scored.sort(key=lambda x: (not x["is_followable"], x["rank"]))

    followable_count = sum(1 for s in scored if s["is_followable"])
    logger.info(
        f"Weekly scoring: {len(scored)} traders scored, "
        f"{followable_count} followable (week {week_str})"
    )
    return scored


def get_active_tracked_traders() -> list[dict]:
    """Return all active tracked traders from the database."""
    db = get_db()
    return list(db["tracked_traders"].rows_where("status = ?", ["active"]))


def run_weekly_pipeline():
    """
    Complete weekly pipeline:
    1. Snapshot leaderboards across all categories
    2. Compute trader scores
    3. Update tracked trader list
    4. Return summary
    """
    logger.info("=" * 60)
    logger.info("Starting weekly leaderboard pipeline...")
    logger.info("=" * 60)

    week = get_current_iso_week()
    
    # Step 1: Snapshot
    entries_saved = snapshot_leaderboard(week=week)
    
    # Step 2 & 3: Score & update tracked traders
    scored = compute_weekly_trader_scores(week=week)
    
    # Summary
    active = get_active_tracked_traders()
    logger.info(f"Weekly pipeline complete. {len(active)} active tracked traders.")
    
    return {
        "week": week,
        "entries_saved": entries_saved,
        "traders_scored": len(scored),
        "active_tracked": len(active),
    }