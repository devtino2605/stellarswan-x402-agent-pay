# AGENTS.md — Judge & Autonomous Agent Runbook

## Project Summary
- **Name**: StellarSwan x402
- **Network**: Stellar Testnet (Protocol 30)
- **Soroban Contract ID**: `CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF`
- **Native XLM SAC ID**: `CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC`
- **Live Edge Workbench**: https://stellarswan-x402.hoaicoder0503.workers.dev

## Setup (No Secrets Required)
```bash
pip install -e ".[dev]"
```

## One-Command Demo
```bash
python -m stellarswan_x402 demo
```

## Fresh On-Chain Testnet Soroban Execution (Auto-Funded via Friendbot)
```bash
python -m stellarswan_x402 demo --live-testnet
```

## Verification Commands
```bash
python -m stellarswan_x402 contract-stats
python -m stellarswan_x402 verify-tx 8e7955399e7d0089d8ed86e2c5f2a9c276ca51e3b8f6c35b65a221832315459e
pytest -v
```
