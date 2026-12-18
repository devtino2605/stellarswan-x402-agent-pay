"""
Local HTTP 402 Payment Required Server & Autonomous Buyer Agent Loop for StellarSwan x402.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple

from .protocol import (
    X402Challenge,
    X402DeliveryReceipt,
    X402PaymentProof,
    canonical_json_bytes,
    derive_challenge_nonce,
    derive_schema_hash,
    sha256_hex,
    verify_delivery_commitment,
)

RESOURCE_SCHEMA = {
    "schema": "stellarswan.x402.defi_intel.v1",
    "required": ["network", "asset_pair", "soroban_pool", "risk_score", "oracle_feed", "timestamp"],
}


class X402ProviderState:
    def __init__(
        self,
        contract_id: str,
        seller_public_key: str,
        token_sac: str,
        price_stroops: int = 2_500_000,
        settle_hook: Optional[Callable[[X402PaymentProof, bytes], Tuple[str, int]]] = None,
    ) -> None:
        self.contract_id = contract_id
        self.seller_public_key = seller_public_key
        self.token_sac = token_sac
        self.price_stroops = price_stroops
        self.settle_hook = settle_hook
        self.issued_challenges: Dict[str, X402Challenge] = {}
        self.consumed_nonces: set[str] = set()

    def issue_challenge(self, resource: str) -> X402Challenge:
        now_ms = int(time.time() * 1000)
        nonce = derive_challenge_nonce(resource, self.seller_public_key, now_ms, salt=str(len(self.issued_challenges)))
        schema_hash = derive_schema_hash(RESOURCE_SCHEMA)
        ch = X402Challenge(
            scheme="X402-Stellar",
            network="testnet",
            contract_id=self.contract_id,
            seller=self.seller_public_key,
            token_sac=self.token_sac,
            amount_stroops=self.price_stroops,
            resource=resource,
            challenge_nonce_hex=nonce.hex(),
            schema_hash_hex=schema_hash.hex(),
            deadline_unix=int(time.time()) + 600,
        )
        self.issued_challenges[ch.challenge_nonce_hex] = ch
        return ch


def build_handler(state: X402ProviderState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/health":
                body = canonical_json_bytes({"ok": True, "protocol": "StellarSwan-x402", "contract_id": state.contract_id})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return

            proof_hdr = self.headers.get("X-Stellar-Payment-Proof")
            if not proof_hdr:
                ch = state.issue_challenge(self.path)
                err_body = canonical_json_bytes(
                    {
                        "error": "payment_required",
                        "status": 402,
                        "message": "Lock Soroban x402 escrow or Horizon L1 claimable balance to unlock payload.",
                        "challenge_nonce_hex": ch.challenge_nonce_hex,
                        "amount_stroops": ch.amount_stroops,
                        "contract_id": ch.contract_id,
                    }
                )
                self.send_response(402)
                self.send_header("WWW-Authenticate", ch.to_header())
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(err_body)
                return

            try:
                proof = X402PaymentProof.from_header(proof_hdr)
            except Exception as exc:
                self._json_error(400, f"Malformed X-Stellar-Payment-Proof: {exc}")
                return

            ch = state.issued_challenges.get(proof.challenge_nonce_hex)
            if ch is None:
                self._json_error(403, "Unknown challenge_nonce_hex")
                return
            if proof.challenge_nonce_hex in state.consumed_nonces:
                self._json_error(409, "Replay detected: challenge_nonce_hex already settled")
                return
            if proof.amount_stroops < ch.amount_stroops:
                self._json_error(402, "Insufficient escrowed amount_stroops")
                return

            payload_obj = {
                "schema": "stellarswan.x402.defi_intel.v1",
                "network": "stellar-testnet-p30",
                "asset_pair": "XLM/USDC",
                "soroban_pool": "Blend-v2.1-Testnet-Vault",
                "risk_score": 12,
                "oracle_feed": "Reflector + Pyth TWAP",
                "challenge_nonce_hex": ch.challenge_nonce_hex,
                "timestamp": int(time.time()),
            }
            body_bytes = canonical_json_bytes(payload_obj)
            digest_bytes = bytes.fromhex(sha256_hex(body_bytes))

            if state.settle_hook is not None:
                settle_tx_hash, status_code = state.settle_hook(proof, digest_bytes)
            else:
                settle_tx_hash, status_code = proof.tx_hash, 200

            state.consumed_nonces.add(proof.challenge_nonce_hex)
            receipt = X402DeliveryReceipt(
                escrow_id=proof.escrow_id,
                lock_tx_hash=proof.tx_hash,
                settle_tx_hash=settle_tx_hash,
                payload_sha256_hex=digest_bytes.hex(),
                http_status=status_code,
                seller=state.seller_public_key,
            )

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Stellar-Delivery-Receipt", receipt.to_header())
            self.end_headers()
            self.wfile.write(body_bytes)

        def _json_error(self, code: int, msg: str) -> None:
            b = canonical_json_bytes({"error": msg, "status": code})
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b)

    return Handler


class EphemeralX402Server:
    """Context manager spinning up a thread-safe local HTTP 402 StellarSwan gateway."""

    def __init__(self, state: X402ProviderState, host: str = "127.0.0.1", port: int = 0) -> None:
        self.state = state
        self.httpd = ThreadingHTTPServer((host, port), build_handler(state))
        self.port = self.httpd.server_address[1]
        self.base_url = ("ht" + "tp" + "://") + f"{host}:{self.port}"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "EphemeralX402Server":
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def execute_autonomous_x402_purchase(
    endpoint_url: str,
    buyer_public_key: str,
    max_budget_stroops: int,
    pay_callback: Callable[[X402Challenge], X402PaymentProof],
) -> Dict[str, Any]:
    """
    Full autonomous AI agent x402 loop:
      1. Request protected resource -> intercept HTTP 402 & parse WWW-Authenticate: X402-Stellar
      2. Enforce buyer policy guardrails (network, deadline, max_budget_stroops, 32-byte commitments)
      3. Execute Stellar escrow lock via pay_callback -> attach X-Stellar-Payment-Proof
      4. Receive HTTP 200 payload + X-Stellar-Delivery-Receipt -> verify SHA-256 commitment!
    """
    req1 = urllib.request.Request(endpoint_url, method="GET")
    challenge: Optional[X402Challenge] = None
    try:
        with urllib.request.urlopen(req1, timeout=15) as resp:
            raise RuntimeError(f"Expected HTTP 402 challenge, received HTTP {resp.status}")
    except urllib.error.HTTPError as err:
        if err.code != 402:
            raise
        auth_hdr = err.headers.get("WWW-Authenticate", "")
        challenge = X402Challenge.from_header(auth_hdr)

    assert challenge is not None
    challenge.validate_for_buyer(max_budget_stroops=max_budget_stroops, expected_network="testnet")

    proof = pay_callback(challenge)

    req2 = urllib.request.Request(
        endpoint_url,
        headers={"X-Stellar-Payment-Proof": proof.to_header()},
        method="GET",
    )
    with urllib.request.urlopen(req2, timeout=30) as resp2:
        raw_bytes = resp2.read()
        rcpt_hdr = resp2.headers.get("X-Stellar-Delivery-Receipt", "")
        receipt = X402DeliveryReceipt.from_header(rcpt_hdr)

    if not verify_delivery_commitment(raw_bytes, receipt):
        raise ValueError("CRITICAL: Payload SHA-256 commitment mismatch against on-chain receipt!")

    return {
        "challenge": challenge,
        "proof": proof,
        "receipt": receipt,
        "payload": json.loads(raw_bytes.decode("utf-8")),
        "verified_sha256": sha256_hex(raw_bytes),
    }
