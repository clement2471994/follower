# Follower: Copy-Trading Signal Research for Polymarket

## Core Question

Can we identify consistently profitable traders on Polymarket, analyze their behavior in real-time, and generate actionable signals to follow their trades — with only $100 in capital?

---

## 1. Available Data Sources

### 1.1 Leaderboard API

**Endpoint:** `GET https://data-api.polymarket.com/v1/leaderboard`

This is the primary discovery mechanism. Polymarket publishes ranked lists of top traders by PnL or volume.

**Parameters:**

| Parameter | Type | Options | Default | Description |
|-----------|------|---------|---------|-------------|
| `category` | string | `OVERALL`, `SPORTS`, `POLITICS`, `CRYPTO`, `CULTURE`, `ECONOMICS`, `TECH`, `FINANCE`, `WEATHER`, `ESPORTS`, `MENTIONS` | `OVERALL` | Filter by market category |
| `timePeriod` | string | `DAY`, `WEEK`, `MONTH`, `ALL` | `DAY` | Time window for ranking |
| `orderBy` | string | `PNL`, `VOL` | `PNL` | Sort by profit or volume |
| `limit` | int (1-50) | — | 25 | Max results |
| `offset` | int (0-1000) | — | 0 | Pagination |
| `user` | address | `0x...` | — | Look up a single address |
| `userName` | string | — | — | Look up a single username |

**Example Request:**
```
GET /v1/leaderboard?category=SPORTS&timePeriod=WEEK&orderBy=PNL&limit=10
```

**Response Schema:**
```json
[
  {
    "rank": "1",
    "proxyWallet": "0x56687bf447db6ffa42ffe2204a05edaa20f55839",
    "userName": "SharpTrader42",
    "vol": 125000.50,
    "pnl": 34200.75,
    "profileImage": "https://...",
    "xUsername": "@SharpTrader42",
    "verifiedBadge": true
  }
]
```

**Key Insight:** The leaderboard is a *trailing performance indicator*. Someone at the top of the weekly leaderboard already made their money. The question is: can we follow them *going forward*?

### 1.2 Trades API

**Endpoint:** `GET https://data-api.polymarket.com/trades`

Retrieves individual trades for a specific user or set of markets.

**Parameters:**

| Parameter | Type | Description |
|-----------|------|-------------|
| `user` | address | Filter by trader address |
| `market` | conditionId[] | Filter by market condition IDs |
| `eventId` | int[] | Filter by event IDs |
| `side` | string | `BUY` or `SELL` |
| `limit` | int (0-10000) | Max results (default 100) |
| `offset` | int (0-10000) | Pagination |
| `takerOnly` | boolean | Only taker trades (default true) |

**Response Schema:**
```json
[
  {
    "proxyWallet": "0x56687bf447db6ffa42ffe2204a05edaa20f55839",
    "side": "BUY",
    "asset": "0xabc...",
    "conditionId": "0xdd22472e...",
    "size": 500.0,
    "price": 0.45,
    "timestamp": 1710800000000,
    "title": "Will Lakers beat Celtics?",
    "slug": "lakers-vs-celtics-2026",
    "eventSlug": "nba-playoffs-2026",
    "outcome": "Yes",
    "outcomeIndex": 0,
    "name": "SharpTrader42",
    "pseudonym": "SharpTrader42",
    "transactionHash": "0x..."
  }
]
```

**Key Insight:** The Trades API is the **real-time feed** for copy-trading. Once you've identified a target trader from the leaderboard, you poll this endpoint to see their latest trades.

### 1.3 User Activity API

**Endpoint:** `GET https://data-api.polymarket.com/activity`

Broader activity feed including trades, splits, merges, redeems, rewards, rebates.

**Parameters:**
| Parameter | Description |
|-----------|-------------|
| `user` | **Required.** Trader address |
| `type` | `TRADE`, `SPLIT`, `MERGE`, `REDEEM`, `REWARD`, `CONVERSION`, `MAKER_REBATE`, `TAKER_REBATE`, `REFERRAL_REWARD` |
| `start` / `end` | Unix timestamps for time range |
| `limit` | 0-500 |

### 1.4 User Positions API

**Endpoint:** `GET https://data-api.polymarket.com/v1/data/user/{address}/positions`

Shows what a user currently holds — useful for understanding if a trader is building or exiting a position.

---

## 2. Leaderboard Selection Strategy

### 2.1 The Survivorship Bias Problem

The #1 trader on this week's leaderboard might be:
- Genuinely skilled (good)
- Lucky (bets went their way — bad, will regress to mean)
- A whale throwing size around (irrelevant — you can't match their size)
- Running a one-time arbitrage event that won't repeat

Just grabbing the top 5 PnL traders and blindly following them will lose money.

### 2.2 Multi-Dimensional Filtering

To find traders worth following, we need to filter on multiple axes:

| Filter | Criteria | Rationale |
|--------|----------|-----------|
| **Consistency** | Appears in top 50% for 3+ consecutive weeks | Filters out one-hit wonders |
| **PnL/Volume ratio** | PnL > 5% of volume | Filters out wash traders and break-even whales |
| **Trade frequency** | 5-50 trades/week | Too few = no signal. Too many = probably a bot we can't follow |
| **Average trade size** | $50-$5,000 | Skip micro-traders (noise) and whales (we can't copy at our size) |
| **Category focus** | Concentrated in 1-2 categories | Generalists are harder to evaluate; specialists have domain edge |
| **Verified badge** | Preferred | Slightly reduces bot/scam accounts |

### 2.3 The Weekly Leaderboard Pipeline

```
Sunday 00:00 UTC:
  1. Fetch WEEK leaderboard for each category (SPORTS, POLITICS, CRYPTO, CULTURE)
  2. Cross-reference against LAST week's leaderboard
  3. Flag traders who appear in BOTH with positive PnL
  4. For flagged traders, fetch their trade history for the past 2 weeks
  5. Calculate: PnL/volume ratio, avg trade size, trade frequency, win rate
  6. Score each trader and rank the "followable" list
  7. Begin monitoring their trades in real-time for the upcoming week
```

---

## 3. Real-Time Trade Monitoring

### 3.1 Polling vs WebSocket

Polymarket does **not** provide a WebSocket for individual user trades. The User WebSocket channel is authenticated and only for your own orders. So we must **poll** the REST API.

**Polling Strategy:**
- Frequency: Every 30-60 seconds
- Endpoint: `GET /trades?user={address}&limit=5`
- Only fetch trades since last poll (use timestamp from previous poll)
- Rate limit consideration: Polymarket has rate limits; with 10 tracked traders at 1 poll/min each = 10 req/min, well within limits

### 3.2 What to Extract From Each New Trade

```json
{
  "trader_address": "0x...",
  "trade_id": "0x...txhash",
  "timestamp": 1710800000000,
  "market_title": "Will Lakers beat Celtics?",
  "market_slug": "lakers-vs-celtics-2026",
  "condition_id": "0xdd22472e...",
  "outcome": "Yes",
  "side": "BUY",
  "size": 500.0,
  "price": 0.45
}
```

### 3.3 Signal Generation

Not every trade from a top trader is worth following:

| Trade Characteristic | Signal Strength | Rationale |
|---------------------|-----------------|-----------|
| **Large trade** (>2x their average) | 🟢 Strong | Conviction bet |
| **Contrarian trade** (against current market price trend) | 🟢 Strong | They know something the market doesn't |
| **First trade on a new market** (trader hasn't traded this market before) | 🟡 Medium | Expanding into new territory |
| **Adding to existing position** (same direction as prior holdings) | 🟡 Medium | Conviction increasing |
| **Small trade** (<0.5x their average) | 🔴 Weak | Might be testing, hedging, or adjusting |
| **Closing/reducing position** (opposite direction of holdings) | 🔴 Weak | Could be profit-taking, not a signal |

---

## 4. Copy-Trading Execution at $100 Scale

### 4.1 The Fractional Copy Problem

Top trader buys $5,000 of "Lakers YES" at $0.45. You have $100. The math:

- Their position: $5,000 @ $0.45 = 11,111 tokens
- Your position (2% copy): $100 × 2% = $2 @ $0.45 = 4.4 tokens

Even if the trader is perfectly right and the token resolves to $1.00:
- Their profit: 11,111 × ($1.00 - $0.45) = $6,111
- Your profit: 4.4 × ($1.00 - $0.45) = $2.42

You made $2.42 assuming perfect copy execution. But:

- **Latency:** By the time you see the trade and execute, the price may have moved 1-2 cents. On $2, that's $0.04-0.08 of slippage.
- **Minimum order size:** Polymarket has `min_order_size` per market. If it's $5, you can't even place a $2 order.
- **Fee:** If you market-buy on a sports market, taker fee on $5 at $0.50 = ~$0.04. Not much, but it eats your edge.

### 4.2 Realistic $100 Copy-Trading Economics

With $100, you can realistically follow 2-3 traders at $30-50 allocated per trader. Each trader might generate 2-5 signal-worthy trades per week.

| Scenario | Monthly Expectation |
|----------|-------------------|
| Follow 3 consistently profitable traders | |
| Signal rate: 3 good signals/trader/week = 9 signals/week | |
| Capital per trade: $5-10 | |
| Win rate of copied trades: 55-65% (assuming trader quality) | |
| Average return per winning trade: 20-40% ROI | |
| Average loss per losing trade: -80-100% (binary outcomes) | |
| Expected monthly PnL: **-$5 to +$15** | |

The range is wide because at 36 trades/month with $5-10 each, a few bad beats swing results significantly. You can't diversify enough with $100.

### 4.3 Risk Management Rules

```
1. Never allocate more than 10% of capital to a single trade ($10 max)
2. Never copy more than 3 traders simultaneously
3. If a tracked trader has 3 consecutive losing trades → drop them
4. If total portfolio drops 20% → stop copying, re-evaluate
5. Only copy trades on markets with clear resolution criteria
6. Never copy trades with less than 24 hours to resolution
7. Always use limit orders, never market-buy
```

---

## 5. Why Pure Copy-Trading Fails at $100

The math is brutal for the same reasons Strategies 1-3 were hard:

1. **You're always a taker** — copying means market-buying or market-selling. You pay the taker fee every time.
2. **Latency penalty** — Polymarket doesn't have a "follow" button. You see the trade via REST API polling (30-60s delay), then execute manually or via bot (another 5-30s). In that time, the price already moved against you by 1-3 cents.
3. **Minimum sizes** — Polymarket's min order size prevents true fractional copying. You're forced into $5+ per trade even if the proportional copy would be $2.
4. **Binary outcomes** — unlike stocks where copying a good trader gives you partial upside/downside, prediction markets are binary. You either win the full amount or lose it all. Copying 4 trades where 3 win and 1 loses can still be net negative if the loss was your largest position.
5. **No edge after fees + latency** — the 1-3 cent slippage from latency, plus taker fee, means you need the copied trader to be *significantly* better than 55% accurate. Even a 60% win rate trader might only net you break-even after your execution costs.

---

## 6. What Actually Works: Signal-Enhanced Betting

Instead of mechanically copying every trade, use the leaderboard data as ONE input into a broader decision framework:

### 6.1 The Consensus Signal

When MULTIPLE top traders independently take the same position on the same market within a short window, that's a stronger signal than any single trade.

**Example:**
- Trader A (ranked #3 SPORTS, 3 consecutive weeks of profit) buys "Lakers YES" at $0.45
- Trader B (ranked #7 SPORTS, 2 consecutive weeks of profit) buys "Lakers YES" at $0.46
- Trader C (ranked #12 OVERALL) buys "Lakers YES" at $0.47
- Time window: all within 4 hours

This is a **consensus signal**. Three independently profitable traders arriving at the same conclusion. This is far more actionable than any single trade.

### 6.2 The Divergence Signal

When a top-ranked trader takes a position that CONTRADICTS the current market price trend, that's interesting.

**Example:**
- "Lakers YES" has been falling from $0.60 to $0.40 over 2 days (market is bearish)
- Top-ranked trader buys $3,000 of "Lakers YES" at $0.41
- This is a contrarian bet against momentum

The trader is either catching a falling knife (bad) or sees value the market missed (good). Cross-reference with Azuro odds: if Azuro also shows Lakers at 40%+ implied probability while Polymarket is at $0.41, the trader might be right.

### 6.3 The Exit Signal

When a top-ranked trader starts CLOSING a position they've held for days/weeks, that's potentially more valuable than their entry signal. It tells you when the smart money thinks the edge is gone.

**Challenge:** You can't see their full portfolio easily. You'd need to track all their trades over time and reconstruct their position. The Positions API helps but only shows current holdings, not history.

---

## 7. The Follower System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    Follower Engine                        │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌──────────────────┐                                   │
│  │ Leaderboard Poller│  ← Weekly: fetch all categories  │
│  │ (Sundays 00:00)  │    Cross-ref with prior weeks     │
│  └────────┬─────────┘                                   │
│           │                                              │
│  ┌────────▼─────────┐                                   │
│  │ Trader Analyzer  │  ← Score traders on:              │
│  │                  │    consistency, PnL/vol, size,     │
│  │                  │    frequency, category focus       │
│  └────────┬─────────┘                                   │
│           │                                              │
│  ┌────────▼─────────┐                                   │
│  │ Trade Monitor    │  ← Every 30-60s: poll /trades     │
│  │ (Real-time)      │    for each tracked trader        │
│  └────────┬─────────┘                                   │
│           │                                              │
│  ┌────────▼─────────┐                                   │
│  │ Signal Generator │  ← Filter trades:                 │
│  │                  │    - Consensus (multi-trader)      │
│  │                  │    - Divergence (vs market trend)  │
│  │                  │    - Exit signal                   │
│  └────────┬─────────┘                                   │
│           │                                              │
│  ┌────────▼─────────┐                                   │
│  │ Alert / Log      │  ← For $100: human-in-the-loop    │
│  │                  │    Log all signals, paper trade    │
│  │                  │    After 3 months validation,      │
│  │                  │    execute manually on strong ones │
│  └──────────────────┘                                   │
│                                                          │
├─────────────────────────────────────────────────────────┤
│  Database: tracked traders, trade history, signals, P&L  │
└─────────────────────────────────────────────────────────┘
```

---

## 8. Phase Plan

### Phase 0: $0 — Data Collection & Backtesting

```
Duration: 4-8 weeks
- Write the leaderboard poller (runs every Sunday)
- Write the trade poller (poll every 60s for a set of tracked traders)
- Build the trader scoring system
- Log everything to a database
- DO NOT execute any trades
- After 4 weeks: analyze the data. 
  - Did the "consensus signal" actually predict winners?
  - What was the PnL if we had blindly copied top 3 traders?
  - What was the PnL if we only copied "consensus" signals?
```

### Phase 1: $50 — Paper Trading with Live Data

```
Duration: 4-8 weeks
- Run the full system in real-time
- Generate signals as if you were trading
- Track a paper P&L (simulated fills at market price + 30s)
- Validate: does the system generate positive expectancy after
  realistic latency and taker fees?
```

### Phase 2: $100 — Selective Manual Execution

```
Duration: Ongoing
- Only act on the strongest signals (consensus from 3+ top traders)
- Max $10 per trade
- Max 3 concurrent positions
- Execute manually after reviewing the signal
- Track real P&L vs paper P&L (measure execution slippage)
```

---

## 9. Key Risks

| Risk | Mitigation |
|------|------------|
| **Top traders are lucky, not skilled** | Require 3+ consecutive profitable weeks before following |
| **Trader changes strategy** | Weekly re-evaluation; drop traders who fall off leaderboard |
| **Latency eats all edge** | Only act on signals where edge is large enough (>5% from current market) |
| **Copied trader is a bot** | Bots fill instantly. By the time you see their trade via REST, the move is over. Filter for manual-looking trade patterns. |
| **Leaderboard gaming** | Some traders pump volume to appear, wash trading. The PnL/VOL ratio filter catches this. |
| **You become the exit liquidity** | The top trader might be distributing (selling into strength). Without seeing their full book, you might be the one they're selling to. |

---

## 10. Summary: Is Copy-Trading Worth It at $100?

**As pure mechanical copy-trading:** No. Latency + fees + minimum sizes kill the edge. You'd be better off flipping a coin.

**As a signal-enhanced manual approach:** Possibly. If you combine leaderboard consensus signals with your own analysis (and cross-reference with Azuro odds from the MarketMaker project), you might find 2-4 genuinely good opportunities per month worth $5-10 each.

**The real value:** Just like MarketMaker, Phase 0 costs $0 and teaches you everything. Building the leaderboard analyzer, trade monitor, and signal generator is the learning. Whether you ever execute a trade is secondary.

**The dream integration:** Follower + MarketMaker. When Follower detects 3 top traders all buying "Lakers YES" AND MarketMaker shows Azuro's odds imply a cheaper price on their platform, you've got a triple-confirmation signal: smart money consensus + cross-platform price validation + specific execution venue.

But that's for when you have $5,000+. For now, build Follower with $0 and paper trade.