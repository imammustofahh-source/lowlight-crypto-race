# Lowlight Crypto Desk — strategy

## The idea in one line

Risk a sliver, bank the first favourable drift, and refuse to let one
candle decide the ranking: 5% of equity across BTC/ETH/SOL in twelve
tranches, take-profit at +0.05% of starting equity, stop-loss at
−0.12%, then flat and done.

## Why variance-starved wins under MPPM (gamma = 10)

MPPM with a large risk-aversion parameter does not reward the highest
expected return; it rewards the best return *per unit of variance*, and
at gamma = 10 the variance penalty dominates quickly. A full-size crypto
position might have a slightly positive drift over a day, but its
account-level volatility is so large that the certainty-equivalent score
is dragged below the do-nothing baseline for most of the distribution.

Lowlight attacks the penalty term directly:

- **Exposure scaling.** At 5% exposure, account-level volatility is
  roughly one twentieth of a full position's. Variance falls by a factor
  of about 400, while the expected drift only falls by a factor of 20.
  That trade — giving up mean much more slowly than variance — is exactly
  what a gamma-10 score pays for.
- **Diversification across three symbols.** BTC 55% / ETH 30% / SOL 15%
  keeps the book anchored to the deepest, least jumpy asset while still
  spreading idiosyncratic moves. No single coin can dominate the result.
- **Tranching.** Twelve orders (four per symbol, interleaved a few
  seconds apart) average the entry across the tape instead of betting on
  one print, and they clear the minimum-fill requirement with margin.
- **Asymmetric exits.** The take-profit (+0.05% of starting equity)
  needs only about a +1% move in the underlying basket at 5% exposure —
  an ordinary favourable drift, not a rally. Once reached, everything
  closes: the gain is locked before it can round-trip. The stop-loss
  (−0.12%, roughly a −2.4% basket move) caps the left tail at a level
  that hurts but cannot bury the account. Trimming both tails compresses
  the outcome distribution further, which is again what the score
  rewards.

## Risk limits

- Maximum exposure: ~5% of equity, long only, no leverage, no shorting.
- Hard exits: +0.05% take-profit and −0.12% stop-loss versus starting
  equity; either one closes every position and stops the bot.
- Runtime guard: the watch loop force-closes and exits after a bounded
  runtime even if neither trigger fires.
- Order tagging: every order carries `mf1.<RACE_COMMIT8>.<n>`; live
  orders are refused if the tag is missing or malformed.
- The bot never re-enters after an exit. One quiet trade, then darkness.

## What this deliberately gives up

Upside. If crypto rips 8% during the race, Lowlight banks its +0.05%
early and watches from the shore while full-size entrants print a
headline number. That is the accepted cost: under gamma = 10, chasing
that tail means accepting a variance penalty that sinks the median
outcome. Lowlight is built to finish with a small, controlled,
repeatable result rather than a lottery ticket.
