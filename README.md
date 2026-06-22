# Follower

Copy-trading signal system for Polymarket. Identifies consistently profitable traders via the leaderboard, monitors their trades in real-time, and generates actionable signals — consensus, divergence, and exit signals — for manual or automated execution.

## Project Status

🚧 **Phase 0: Research & Planning** — Initial research complete. See [docs/research.md](docs/research.md).

## Architecture

```
Follower/
├── docs/               # Research and design documents
│   └── research.md     # API analysis, selection strategy, signal design
├── src/                # Source code (to be implemented)
│   ├── leaderboard/    # Leaderboard poller and trader scoring
│   ├── monitor/        # Real-time trade monitor (REST polling)
│   ├── signals/        # Signal generation: consensus, divergence, exit
│   └── alerts/         # Notification and logging
├── config/             # Configuration files
├── tests/              # Test suite
└── README.md
```

## How It Works

1. **Weekly Leaderboard Analysis:** Every Sunday, fetch leaderboards across all categories. Cross-reference with prior weeks to find consistently profitable traders.
2. **Multi-Dimensional Scoring:** Score traders on consistency, PnL/volume ratio, trade frequency, average size, and category focus.
3. **Real-Time Monitoring:** Poll the Trades API every 30-60s for tracked traders.
4. **Signal Generation:**
   - **Consensus Signal:** Multiple top traders independently take the same position
   - **Divergence Signal:** Top trader bets against market momentum
   - **Exit Signal:** Top trader closes or reduces a position
5. **Human-in-the-Loop:** Signals are logged and reviewed. Only the strongest (3+ trader consensus) are executed, manually, at $5-10 per trade.

## Data Sources

| API | Endpoint | Purpose |
|-----|----------|---------|
| Leaderboard | `GET /v1/leaderboard` | Discover top traders by PnL/volume |
| Trades | `GET /trades?user={address}` | Real-time trade monitoring |
| Activity | `GET /activity?user={address}` | Full activity history |
| Positions | `GET /v1/data/user/{address}/positions` | Current holdings analysis |

## Phase Plan

| Phase | Capital | Activity | Duration |
|-------|---------|----------|----------|
| 0 | $0 | Build system, backtest signals | 4-8 weeks |
| 1 | $50 | Paper trade with live data | 4-8 weeks |
| 2 | $100 | Selective manual execution | Ongoing |

## Future Integration

Follower + [MarketMaker](../MarketMaker): When Follower detects smart money consensus AND MarketMaker identifies a cross-platform pricing edge on Azuro, you have triple-confirmation signals for maximum conviction bets.

## License

TBD