"""
Comprehensive Unit & Integration Test Suite for StellarSwan x402.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
import pytest

from stellarswan_x402.http_gateway import (
    EphemeralX402Server,
    RESOURCE_SCHEMA,
    X402ProviderState,
    execute_autonomous_x402_purchase,
)
from stellarswan_x402.protocol import (
    X402Challenge,
    X402DeliveryReceipt,
    X402PaymentProof,
    canonical_json_bytes,
    derive_challenge_nonce,
    derive_schema_hash,
    sha256_hex,
    verify_delivery_commitment,
)

SAMPLE_CONTRACT = "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC"
SAMPLE_SELLER = "GBSBSLAYD4QISVWAGEZEF3W5K5POCWS4F4DN2HKGUML3QDUZXDQ727ND"
SAMPLE_BUYER = "GDDYJ2P6JPPO7IRYX4SZMOU2VZFJQC6E2HGHGM44JBK6DWB4TGF55OYG"


def _make_challenge(amount: int = 2_500_000, deadline_offset: int = 300, network: str = "testnet") -> X402Challenge:
    nonce = derive_challenge_nonce("/v1/intel", SAMPLE_SELLER, 1766050000000, "s1")
    schema = derive_schema_hash(RESOURCE_SCHEMA)
    return X402Challenge(
        scheme="X402-Stellar",
        network=network,
        contract_id=SAMPLE_CONTRACT,
        seller=SAMPLE_SELLER,
        token_sac=SAMPLE_CONTRACT,
        amount_stroops=amount,
        resource="/v1/intel",
        challenge_nonce_hex=nonce.hex(),
        schema_hash_hex=schema.hex(),
        deadline_unix=int(time.time()) + deadline_offset,
    )


def test_canonical_json_determinism():
    a = {"b": 2, "a": [1, 3], "c": {"z": True, "y": False}}
    b = {"c": {"y": False, "z": True}, "a": [1, 3], "b": 2}
    assert canonical_json_bytes(a) == canonical_json_bytes(b)
    assert sha256_hex(a) == sha256_hex(b)


def test_challenge_nonce_and_schema_hash_32_bytes():
    n1 = derive_challenge_nonce("/v1/a", SAMPLE_SELLER, 1000, "x")
    n2 = derive_challenge_nonce("/v1/a", SAMPLE_SELLER, 1000, "y")
    sh = derive_schema_hash(RESOURCE_SCHEMA)
    assert len(n1) == 32
    assert len(sh) == 32
    assert n1 != n2


def test_challenge_header_roundtrip():
    ch = _make_challenge()
    hdr = ch.to_header()
    assert hdr.startswith('X402-Stellar challenge="')
    parsed = X402Challenge.from_header(hdr)
    assert parsed == ch


def test_challenge_from_header_rejects_bad_scheme():
    with pytest.raises(ValueError, match="Unsupported WWW-Authenticate"):
        X402Challenge.from_header('Bearer token="abc"')


def test_buyer_guardrail_rejects_over_budget():
    ch = _make_challenge(amount=50_000_000)
    with pytest.raises(ValueError, match="exceeds buyer budget"):
        ch.validate_for_buyer(max_budget_stroops=10_000_000)


def test_buyer_guardrail_rejects_expired_deadline():
    ch = _make_challenge(deadline_offset=-10)
    with pytest.raises(ValueError, match="already expired"):
        ch.validate_for_buyer(max_budget_stroops=10_000_000)


def test_buyer_guardrail_rejects_wrong_network():
    ch = _make_challenge(network="mainnet")
    with pytest.raises(ValueError, match="Network mismatch"):
        ch.validate_for_buyer(max_budget_stroops=10_000_000, expected_network="testnet")


def test_payment_proof_roundtrip():
    proof = X402PaymentProof(
        mode="soroban_escrow",
        network="testnet",
        buyer=SAMPLE_BUYER,
        tx_hash="f" * 64,
        escrow_id=42,
        challenge_nonce_hex="a" * 64,
        amount_stroops=2_500_000,
    )
    assert X402PaymentProof.from_header(proof.to_header()) == proof


def test_delivery_commitment_detects_tampered_payload():
    authentic_body = canonical_json_bytes({"price": "0.42", "ok": True})
    tampered_body = canonical_json_bytes({"price": "99.99", "ok": True})
    rcpt = X402DeliveryReceipt(
        escrow_id=1,
        lock_tx_hash="1" * 64,
        settle_tx_hash="2" * 64,
        payload_sha256_hex=sha256_hex(authentic_body),
        http_status=200,
        seller=SAMPLE_SELLER,
    )
    assert verify_delivery_commitment(authentic_body, rcpt) is True
    assert verify_delivery_commitment(tampered_body, rcpt) is False


def test_delivery_commitment_rejects_non_200_status():
    body = canonical_json_bytes({"error": "upstream_down"})
    rcpt = X402DeliveryReceipt(
        escrow_id=1,
        lock_tx_hash="1" * 64,
        settle_tx_hash="2" * 64,
        payload_sha256_hex=sha256_hex(body),
        http_status=503,
        seller=SAMPLE_SELLER,
    )
    assert verify_delivery_commitment(body, rcpt) is False


def test_full_http_402_autonomous_handshake_and_replay_protection():
    state = X402ProviderState(
        contract_id=SAMPLE_CONTRACT,
        seller_public_key=SAMPLE_SELLER,
        token_sac=SAMPLE_CONTRACT,
        price_stroops=2_500_000,
        settle_hook=lambda proof, digest: ("9" * 64, 200),
    )
    captured_proofs = []

    def pay_cb(ch: X402Challenge) -> X402PaymentProof:
        p = X402PaymentProof(
            mode="soroban_escrow",
            network="testnet",
            buyer=SAMPLE_BUYER,
            tx_hash="8" * 64,
            escrow_id=7,
            challenge_nonce_hex=ch.challenge_nonce_hex,
            amount_stroops=ch.amount_stroops,
        )
        captured_proofs.append(p)
        return p

    with EphemeralX402Server(state) as srv:
        # Health check works without payment
        with urllib.request.urlopen(f"{srv.base_url}/health", timeout=5) as hresp:
            assert hresp.status == 200

        # End-to-end 402 -> Pay -> 200 OK verified purchase
        res = execute_autonomous_x402_purchase(
            endpoint_url=f"{srv.base_url}/v1/stellar-defi-risk",
            buyer_public_key=SAMPLE_BUYER,
            max_budget_stroops=5_000_000,
            pay_callback=pay_cb,
        )
        assert res["payload"]["schema"] == "stellarswan.x402.defi_intel.v1"
        assert res["receipt"].settle_tx_hash == "9" * 64
        assert res["verified_sha256"] == res["receipt"].payload_sha256_hex

        # Replaying the exact same proof header must return HTTP 409 Conflict
        replay_req = urllib.request.Request(
            f"{srv.base_url}/v1/stellar-defi-risk",
            headers={"X-Stellar-Payment-Proof": captured_proofs[0].to_header()},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(replay_req, timeout=5)
        assert exc_info.value.code == 409


def test_http_server_rejects_underpaid_proof():
    state = X402ProviderState(
        contract_id=SAMPLE_CONTRACT,
        seller_public_key=SAMPLE_SELLER,
        token_sac=SAMPLE_CONTRACT,
        price_stroops=2_500_000,
    )
    with EphemeralX402Server(state) as srv:
        with pytest.raises(urllib.error.HTTPError) as e402:
            urllib.request.urlopen(f"{srv.base_url}/v1/stellar-defi-risk", timeout=5)
        ch = X402Challenge.from_header(e402.value.headers["WWW-Authenticate"])

        underpaid = X402PaymentProof(
            mode="soroban_escrow",
            network="testnet",
            buyer=SAMPLE_BUYER,
            tx_hash="5" * 64,
            escrow_id=1,
            challenge_nonce_hex=ch.challenge_nonce_hex,
            amount_stroops=100_000,  # Less than 2_500_000 required
        )
        req = urllib.request.Request(
            f"{srv.base_url}/v1/stellar-defi-risk",
            headers={"X-Stellar-Payment-Proof": underpaid.to_header()},
        )
        with pytest.raises(urllib.error.HTTPError) as e_under:
            urllib.request.urlopen(req, timeout=5)
        assert e_under.value.code == 402


def test_testnet_artifacts_populated():
    from stellarswan_x402.ledger import TESTNET_CONTRACT_ARTIFACTS

    assert TESTNET_CONTRACT_ARTIFACTS["contract_id"].startswith("C")
    assert len(TESTNET_CONTRACT_ARTIFACTS["contract_id"]) == 56
    assert len(TESTNET_CONTRACT_ARTIFACTS["verified_transactions"]) == 8
    for name, txh in TESTNET_CONTRACT_ARTIFACTS["verified_transactions"].items():
        assert len(txh) == 64, f"Invalid tx hash for {name}"


def test_live_soroban_testnet_contract_stats():
    from stellarswan_x402.ledger import TESTNET_CONTRACT_ARTIFACTS, StellarSwanLedgerClient

    client = StellarSwanLedgerClient()
    stats = client.read_protocol_stats(TESTNET_CONTRACT_ARTIFACTS["deployer_public_key"])
    assert stats["total_escrows"] >= 2
    assert stats["total_settled"] >= 1
    assert stats["total_refunded"] >= 1
    assert stats["total_volume_stroops"] >= 25_000_000


def test_cli_one_command_demo_exits_zero():
    from stellarswan_x402.cli import main

    rc = main(["demo"])
    assert rc == 0
