"""
StellarSwan x402 — Autonomous AI Agent Escrow & Verifiable Output-Commitment Protocol on Stellar.
"""

from .protocol import (
    X402Challenge,
    X402PaymentProof,
    X402DeliveryReceipt,
    canonical_json_bytes,
    sha256_hex,
    derive_challenge_nonce,
    derive_schema_hash,
    verify_delivery_commitment,
)
from .ledger import (
    TESTNET_CONTRACT_ARTIFACTS,
    StellarSwanLedgerClient,
)

__version__ = "0.1.0"
__all__ = [
    "X402Challenge",
    "X402PaymentProof",
    "X402DeliveryReceipt",
    "canonical_json_bytes",
    "sha256_hex",
    "derive_challenge_nonce",
    "derive_schema_hash",
    "verify_delivery_commitment",
    "TESTNET_CONTRACT_ARTIFACTS",
    "StellarSwanLedgerClient",
]
