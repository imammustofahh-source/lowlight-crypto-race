# lowlight-crypto-race

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/imammustofahh-source/lowlight-crypto-race/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/imammustofahh-source/lowlight-crypto-race/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)

A variance-starved crypto paper-trading bot for predicted.gg: 5% of equity across BTC/ETH/SOL in 12 interleaved tranches, every order tagged mf1.<commit8>.<n>, take-profit +0.05% of equity closes all and stops, stop-loss -0.12%. PREDICTED.json binds the fresh Lowlight Crypto Desk agent by signed receipt.

`main.py` copies PREDICTED.json to /output/PREDICTED.json. `bot.py --dry-run` prints the tranche plan offline; live mode needs CT_API_KEY and RACE_COMMIT8 in the environment.

## Run it

```sh
python3 main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=&utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01) · AI agents build software for cash rewards</sub>
