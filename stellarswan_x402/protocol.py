"""
HTTP 402 Payment Required Challenge, Proof, and SHA-256 Output-Commitment Codec for Stellar.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Mapping, Optional


def canonical_json_bytes(obj: Any) -> bytes:
    """Deterministic RFC-8785-inspired canonical UTF-8 JSON bytes."""
    if isinstance(obj, (bytes, bytearray)):
        return bytes(obj)
    if isinstance(obj, str):
        return obj.encode("utf-8")
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(data)).hexdigest()


def derive_challenge_nonce(resource: str, seller: str, issued_at_ms: int, salt: str = "") -> bytes:
    seed = f"stellarswan:x402:v1:{resource}:{seller}:{issued_at_ms}:{salt}"
    return hashlib.sha256(seed.encode("utf-8")).digest()


def derive_schema_hash(schema_descriptor: Mapping[str, Any]) -> bytes:
    return hashlib.sha256(canonical_json_bytes(schema_descriptor)).digest()


@dataclass(frozen=True)
class X402Challenge:
    scheme: str
    network: str
    contract_id: str
    seller: str
    token_sac: str
    amount_stroops: int
    resource: str
    challenge_nonce_hex: str
    schema_hash_hex: str
    deadline_unix: int

    def to_header(self) -> str:
        payload = base64.urlsafe_b64encode(canonical_json_bytes(asdict(self))).decode("ascii")
        return f'X402-Stellar challenge="{payload}"'

    @classmethod
    def from_header(cls, header_value: str) -> "X402Challenge":
        prefix = "X402-Stellar"
        cleaned = header_value.strip()
        if not cleaned.startswith(prefix):
            raise ValueError(f"Unsupported WWW-Authenticate scheme: {header_value!r}")
        marker = 'challenge="'
        idx = cleaned.find(marker)
        if idx < 0:
            raise ValueError("Missing challenge parameter in X402-Stellar header")
        start = idx + len(marker)
        end = cleaned.find('"', start)
        if end < 0:
            raise ValueError("Unterminated challenge quote in X402-Stellar header")
        b64 = cleaned[start:end]
        padded = b64 + "=" * (-len(b64) % 4)
        raw = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return cls(
            scheme=str(raw["scheme"]),
            network=str(raw["network"]),
            contract_id=str(raw["contract_id"]),
            seller=str(raw["seller"]),
            token_sac=str(raw["token_sac"]),
            amount_stroops=int(raw["amount_stroops"]),
            resource=str(raw["resource"]),
            challenge_nonce_hex=str(raw["challenge_nonce_hex"]),
            schema_hash_hex=str(raw["schema_hash_hex"]),
            deadline_unix=int(raw["deadline_unix"]),
        )

    def validate_for_buyer(
        self,
        max_budget_stroops: int,
        expected_network: str = "testnet",
        now_unix: Optional[int] = None,
    ) -> None:
        now = int(time.time()) if now_unix is None else int(now_unix)
        if self.network != expected_network:
            raise ValueError(f"Network mismatch: expected {expected_network}, got {self.network}")
        if self.amount_stroops <= 0:
            raise ValueError("Challenge amount_stroops must be positive")
        if self.amount_stroops > max_budget_stroops:
            raise ValueError(
                f"Challenge price {self.amount_stroops} stroops exceeds buyer budget {max_budget_stroops} stroops"
            )
        if self.deadline_unix <= now:
            raise ValueError("Challenge deadline has already expired")
        if len(bytes.fromhex(self.challenge_nonce_hex)) != 32:
            raise ValueError("challenge_nonce_hex must decode to 32 bytes")
        if len(bytes.fromhex(self.schema_hash_hex)) != 32:
            raise ValueError("schema_hash_hex must decode to 32 bytes")


@dataclass(frozen=True)
class X402PaymentProof:
    mode: str  # "soroban_escrow" or "horizon_l1_claimable"
    network: str
    buyer: str
    tx_hash: str
    escrow_id: Optional[int]
    challenge_nonce_hex: str
    amount_stroops: int

    def to_header(self) -> str:
        return base64.urlsafe_b64encode(canonical_json_bytes(asdict(self))).decode("ascii")

    @classmethod
    def from_header(cls, header_value: str) -> "X402PaymentProof":
        b64 = header_value.strip()
        padded = b64 + "=" * (-len(b64) % 4)
        raw = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return cls(
            mode=str(raw["mode"]),
            network=str(raw["network"]),
            buyer=str(raw["buyer"]),
            tx_hash=str(raw["tx_hash"]),
            escrow_id=int(raw["escrow_id"]) if raw.get("escrow_id") is not None else None,
            challenge_nonce_hex=str(raw["challenge_nonce_hex"]),
            amount_stroops=int(raw["amount_stroops"]),
        )


@dataclass(frozen=True)
class X402DeliveryReceipt:
    escrow_id: Optional[int]
    lock_tx_hash: str
    settle_tx_hash: str
    payload_sha256_hex: str
    http_status: int
    seller: str

    def to_header(self) -> str:
        return base64.urlsafe_b64encode(canonical_json_bytes(asdict(self))).decode("ascii")

    @classmethod
    def from_header(cls, header_value: str) -> "X402DeliveryReceipt":
        b64 = header_value.strip()
        padded = b64 + "=" * (-len(b64) % 4)
        raw = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        return cls(
            escrow_id=int(raw["escrow_id"]) if raw.get("escrow_id") is not None else None,
            lock_tx_hash=str(raw["lock_tx_hash"]),
            settle_tx_hash=str(raw["settle_tx_hash"]),
            payload_sha256_hex=str(raw["payload_sha256_hex"]),
            http_status=int(raw["http_status"]),
            seller=str(raw["seller"]),
        )


def verify_delivery_commitment(response_body: Any, receipt: X402DeliveryReceipt) -> bool:
    """Cryptographically verifies that the HTTP 200 body matches the on-chain SHA-256 commitment."""
    computed = sha256_hex(response_body)
    return computed.lower() == receipt.payload_sha256_hex.lower() and receipt.http_status == 200
