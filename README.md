# StellarSwan x402 — Autonomous AI Agent Escrow & Verifiable Output-Commitment Protocol on Stellar

[![Live Demo](https://img.shields.io/badge/Live_Workbench-Cloudflare_Workers-0ea5e9)](https://stellarswan-x402.hoaicoder0503.workers.dev)
[![Stellar Network](https://img.shields.io/badge/Stellar-Testnet_Protocol_30-22c55e)](https://stellar.expert/explorer/testnet/contract/CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Built for Stellar Hacks: Full Orbit (December 2026)** — uniting **AI Agent Wallets**, **x402 Micro-Payments**, and **Soroban Smart Contract Escrow (SAC)** so autonomous agents never lose funds to broken or dishonest HTTP 402 endpoints.

- **Live Interactive Workbench & Edge x402 API**: [https://stellarswan-x402.hoaicoder0503.workers.dev](https://stellarswan-x402.hoaicoder0503.workers.dev)
- **Deployed Soroban Escrow Contract (Testnet)**: [`CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF`](https://stellar.expert/explorer/testnet/contract/CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF)
- **Native XLM Stellar Asset Contract (SAC)**: `CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC`

---

## 1. What It Does & Why Stellar Needs It

Standard HTTP `402 Payment Required` (`x402`) flows force a buyer agent to push an irreversible upfront transfer before seeing a single byte of the seller's HTTP response. If the upstream API times out (`503`), returns truncated JSON, or serves stale data, the buyer agent's funds are permanently lost.

**StellarSwan x402** upgrades agent-to-agent x402 commerce into an **atomic, non-custodial Proof-of-Delivery protocol** running natively on Stellar Protocol 30:

1. **Challenge (`HTTP 402`)**: A protected API responds with `WWW-Authenticate: X402-Stellar challenge="..."` binding a unique 32-byte `challenge_nonce`, expected JSON `schema_hash`, `amount_stroops`, `token_sac` (XLM, USDC, PYUSD, EURC via Stellar Asset Contract), and `deadline_unix`.
2. **Escrow Lock (`create_escrow`)**: The buyer agent validates budget/network/deadline guardrails and locks SAC tokens inside `StellarSwanEscrow` (`CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF`), enforcing on-chain nonce replay protection (`ChallengeNonceReplay`).
3. **Atomic Proof-of-Delivery Settlement (`settle_with_proof`)**: The seller API computes the canonical `SHA-256` digest of its `HTTP 200` payload, commits `payload_sha256` permanently on-chain to unlock the escrowed SAC tokens in ~5 seconds, and returns `X-Stellar-Delivery-Receipt` alongside the response body. The buyer SDK cryptographically verifies `SHA-256(body) == receipt.payload_sha256_hex`.
4. **Zero-Custody Failure Recovery (`seller_abort_refund` & `refund_expired`)**:
   - If the seller's upstream inference/oracle fails (`HTTP 503`), `seller_abort_refund` immediately returns `100%` of locked tokens to the buyer.
   - Once `ledger.timestamp() > deadline`, `refund_expired` is keeper-callable and deterministically returns `100%` strictly to `escrow.buyer`—so cold-key watchdogs can sweep timed-out agent escrows without hot-key exposure.
5. **Dual-Rail Horizon L1 Mode**: For ultra-lightweight edge workers that prefer zero-WASM L1 primitives, `StellarSwanLedgerClient` also implements time-windowed `CreateClaimableBalance` + `ClaimClaimableBalance` paired with `ManageData` SHA-256 receipt anchoring.

---

## 2. Who It Is For

- **Autonomous AI Agents & MCP Tool Providers** monetizing per-call inference, DeFi risk feeds, oracle lookups, and code audits in XLM or Stellar stablecoins (`USDC`, `PYUSD`, `EURC`, `USDe`).
- **Stellar DeFi & Data Builders** who want drop-in HTTP `402` monetization middleware without custodial API-key billing, Stripe minimums, or chargeback fraud.

---

## 3. Verified On-Chain Stellar Testnet Artifacts

All contracts and transactions below were executed live on **Stellar Testnet (Protocol 30)** and can be verified on Stellar.Expert or directly via our CLI / live Worker:

| Component / Transaction | Identifier / Hash | Ledger | Explorer Link |
| --- | --- | --- | --- |
| **Soroban Escrow Contract ID** | `CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF` | `6314005` | [Inspect Contract](https://stellar.expert/explorer/testnet/contract/CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF) |
| **1. Upload Soroban WASM (`23,153 B`)** | `5fb7f9db673c7b0bd80a8f46e0a3dc2754ad3434cb75afda83e61cc36fdd62ec` | `6314004` | [View Tx](https://stellar.expert/explorer/testnet/tx/5fb7f9db673c7b0bd80a8f46e0a3dc2754ad3434cb75afda83e61cc36fdd62ec) |
| **2. Instantiate `StellarSwanEscrow`** | `8cb167ede1faa0199bce00dc16f5c49357a8413d2c5df972e665dd2ff98e0ed6` | `6314005` | [View Tx](https://stellar.expert/explorer/testnet/tx/8cb167ede1faa0199bce00dc16f5c49357a8413d2c5df972e665dd2ff98e0ed6) |
| **3. Escrow #1 Lock (`2.5 XLM` SAC)** | `ccb90032a03d3748071593c1fec5c3dc8c3911b1df16dc52db3e5e4f4d68ebe0` | `6314006` | [View Tx](https://stellar.expert/explorer/testnet/tx/ccb90032a03d3748071593c1fec5c3dc8c3911b1df16dc52db3e5e4f4d68ebe0) |
| **4. Escrow #1 `settle_with_proof` (`200 OK`)** | `8e7955399e7d0089d8ed86e2c5f2a9c276ca51e3b8f6c35b65a221832315459e` | `6314007` | [View Tx](https://stellar.expert/explorer/testnet/tx/8e7955399e7d0089d8ed86e2c5f2a9c276ca51e3b8f6c35b65a221832315459e) |
| **5. Escrow #2 Lock (`1.5 XLM` SAC)** | `fc76fe625f001ee3124faf3818d8ecec47d41d732c60ca12a28d276c9e70f41d` | `6314008` | [View Tx](https://stellar.expert/explorer/testnet/tx/fc76fe625f001ee3124faf3818d8ecec47d41d732c60ca12a28d276c9e70f41d) |
| **6. Escrow #2 `seller_abort_refund` (`503`)** | `0cebffae678b38ed1ed9dad21c844b9967ea746e011ccb1fa55f680f081b4c24` | `6314009` | [View Tx](https://stellar.expert/explorer/testnet/tx/0cebffae678b38ed1ed9dad21c844b9967ea746e011ccb1fa55f680f081b4c24) |
| **7. Horizon L1 `ClaimableBalance` Lock (`1.0 XLM`)** | `e2eb39260e17ad53f1c6e2f069ae8f5ef9289d9a0695e8ceb58b62c990071380` | `6314052` | [View Tx](https://stellar.expert/explorer/testnet/tx/e2eb39260e17ad53f1c6e2f069ae8f5ef9289d9a0695e8ceb58b62c990071380) |
| **8. Horizon L1 Claim + `ManageData` Receipt** | `9df8aeb162c03952f078805e1d13839cd55c57b419433403b0fe5384e256e8bb` | `6314053` | [View Tx](https://stellar.expert/explorer/testnet/tx/9df8aeb162c03952f078805e1d13839cd55c57b419433403b0fe5384e256e8bb) |

- **Deployer Account**: `GCWT2X6SID7CDNFQ3ZDMAJCNEFL46UQW4XW6ICTKYVPUAVP5YXFEQUMX`
- **Buyer Agent Account**: `GDDYJ2P6JPPO7IRYX4SZMOU2VZFJQC6E2HGHGM44JBK6DWB4TGF55OYG`
- **Seller Agent Account**: `GBSBSLAYD4QISVWAGEZEF3W5K5POCWS4F4DN2HKGUML3QDUZXDQ727ND`

---

## 4. How to Run (1-Command Demo)

### Prerequisites
- Python `3.10+`
- Optional (only for rebuilding the Rust Soroban WASM contract): Rust `1.84+` with `wasm32v1-none` target

### Setup
```bash
git clone https://github.com/devtino2605/stellarswan-x402-agent-pay.git
cd stellarswan-x402-agent-pay
pip install -e ".[dev]"
```

### Environment Variables (Optional — Zero Secrets Required!)
No environment variables or secrets are required to run the demo or test suite.
- Optional for `--live-testnet` custom accounts: `STELLAR_BUYER_SECRET` and `STELLAR_SELLER_SECRET` (if omitted, `--live-testnet` automatically generates ephemeral Testnet keypairs and funds them for `$0` via Stellar's official `friendbot.stellar.org`).

### One Command to Start the Demo
```bash
python -m stellarswan_x402 demo
```
What this single command does:
1. Queries our live deployed Soroban contract (`CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF`) on `soroban-testnet.stellar.org` via read-only simulation (`get_stats` and `get_escrow(1)`).
2. Verifies all **8 on-chain Testnet transaction hashes** live against `horizon-testnet.stellar.org`.
3. Spins up a local `EphemeralX402Server`, executes an autonomous buyer agent `HTTP 402 -> X-Stellar-Payment-Proof -> HTTP 200` purchase, and cryptographically verifies the `SHA-256` output commitment against `X-Stellar-Delivery-Receipt`.

Want to mint **brand-new** ephemeral Testnet accounts via Friendbot and execute fresh on-chain Soroban `create_escrow` + `settle_with_proof` ledger transactions live? Run:
```bash
python -m stellarswan_x402 demo --live-testnet
```

### Run Test Suites (`100%` Passing)
```bash
# Python SDK, HTTP 402 handshake, tamper detection & live Testnet RPC tests (15/15 passing)
pytest -v

# Rust Soroban smart contract unit tests (4/4 passing)
cd contracts/stellarswan_escrow
cargo test --lib
```

---

## 5. Repository Architecture

```text
stellarswan-x402-agent-pay/
├── contracts/
│   └── stellarswan_escrow/      # Rust Soroban smart contract (soroban-sdk 22)
│       ├── src/lib.rs           # create_escrow, settle_with_proof, seller_abort_refund, refund_expired
│       └── src/test.rs          # Soroban ledger & SAC token unit tests (4/4 passing)
├── stellarswan_x402/            # Python SDK, HTTP 402 middleware & CLI
│   ├── protocol.py              # X402-Stellar headers & canonical SHA-256 commitment verifier
│   ├── ledger.py                # Dual-rail Soroban RPC + Horizon L1 ClaimableBalance client
│   ├── http_gateway.py          # Thread-safe HTTP 402 provider server & autonomous buyer agent
│   └── cli.py                   # 1-command `demo`, `contract-stats`, and `verify-tx` CLI
├── tests/
│   └── test_stellarswan_x402.py # 15 unit, replay-protection & live Testnet RPC integration tests
├── worker/                      # Live Cloudflare Workers dashboard & edge x402 API gateway
│   ├── src/index.js
│   └── wrangler.toml
├── AGENTS.md                    # Machine- & judge-readable 1-command verification instructions
└── pyproject.toml
```

## 6. Transparency Note (What Is Live vs. Optional)
- **100% Real & Live**: Soroban smart contract (`CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF`), Native XLM SAC custody/settlement/refunds, all 8 Stellar Testnet transactions (`Ledgers 6314004–6314053`), Python SDK/CLI, `pytest` & `cargo test` suites, and the live Cloudflare Worker edge gateway ([https://stellarswan-x402.hoaicoder0503.workers.dev](https://stellarswan-x402.hoaicoder0503.workers.dev)) querying `horizon-testnet.stellar.org` in real time.
- **Scope Note**: The live Cloudflare Worker verifies real Horizon Testnet transaction hashes at the edge without holding hot seller private keys in edge env vars; full on-chain Soroban `settle_with_proof` signing runs in the Python SDK (`python -m stellarswan_x402 demo --live-testnet`).
