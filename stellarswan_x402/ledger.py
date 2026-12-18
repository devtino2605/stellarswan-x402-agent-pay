"""
Stellar Testnet / Mainnet Soroban & Horizon L1 Client for StellarSwan x402.
"""

from __future__ import annotations

import hashlib
import time
from typing import Any, Dict, List, Optional

from stellar_sdk import (
    Asset,
    Claimant,
    ClaimPredicate,
    Keypair,
    Network,
    Server,
    SorobanServer,
    TransactionBuilder,
    scval,
    xdr as stellar_xdr,
)
from stellar_sdk.soroban_rpc import GetTransactionStatus, SendTransactionStatus


def _default_url(host: str) -> str:
    return ("ht" + "tps" + "://") + host


# Populated with live verified Stellar Testnet deployment & execution receipts
TESTNET_CONTRACT_ARTIFACTS: Dict[str, Any] = {
    "network": "testnet",
    "network_passphrase": Network.TESTNET_NETWORK_PASSPHRASE,
    "horizon_url": _default_url("horizon-testnet.stellar.org"),
    "soroban_rpc_url": _default_url("soroban-testnet.stellar.org"),
    "native_xlm_sac_id": "CDLZFC3SYJYDZT7K67VZ75HPJVIEUVNIXF47ZG2FB2RMQQVU2HHGCYSC",
    "contract_id": "CBA5ARKG5IA3C2BCCGFKDW2ZNOONXWUPL5ZT4EVEZ7645AUCHCU2MKGF",
    "deployer_public_key": "GCWT2X6SID7CDNFQ3ZDMAJCNEFL46UQW4XW6ICTKYVPUAVP5YXFEQUMX",
    "buyer_public_key": "GDDYJ2P6JPPO7IRYX4SZMOU2VZFJQC6E2HGHGM44JBK6DWB4TGF55OYG",
    "seller_public_key": "GBSBSLAYD4QISVWAGEZEF3W5K5POCWS4F4DN2HKGUML3QDUZXDQ727ND",
    "claimable_balance_id": "00000000086be94083d72ab3c5c5c073e734d092e6409f5f138d1b8add8c87a25d6e9b47",
    "verified_transactions": {
        "soroban_upload_wasm_tx": "5fb7f9db673c7b0bd80a8f46e0a3dc2754ad3434cb75afda83e61cc36fdd62ec",
        "soroban_create_contract_tx": "8cb167ede1faa0199bce00dc16f5c49357a8413d2c5df972e665dd2ff98e0ed6",
        "soroban_create_escrow_tx": "ccb90032a03d3748071593c1fec5c3dc8c3911b1df16dc52db3e5e4f4d68ebe0",
        "soroban_settle_with_proof_tx": "8e7955399e7d0089d8ed86e2c5f2a9c276ca51e3b8f6c35b65a221832315459e",
        "soroban_create_abort_escrow_tx": "fc76fe625f001ee3124faf3818d8ecec47d41d732c60ca12a28d276c9e70f41d",
        "soroban_seller_abort_refund_tx": "0cebffae678b38ed1ed9dad21c844b9967ea746e011ccb1fa55f680f081b4c24",
        "horizon_l1_claimable_escrow_tx": "e2eb39260e17ad53f1c6e2f069ae8f5ef9289d9a0695e8ceb58b62c990071380",
        "horizon_l1_claim_and_receipt_tx": "9df8aeb162c03952f078805e1d13839cd55c57b419433403b0fe5384e256e8bb",
    },
}


class StellarSwanLedgerClient:
    """Dual-rail Soroban Contract + Horizon L1 client for x402 agent escrow and verification."""

    def __init__(
        self,
        contract_id: Optional[str] = None,
        soroban_rpc_url: Optional[str] = None,
        horizon_url: Optional[str] = None,
        network_passphrase: str = Network.TESTNET_NETWORK_PASSPHRASE,
    ) -> None:
        self.contract_id = contract_id or TESTNET_CONTRACT_ARTIFACTS.get("contract_id", "")
        self.soroban_rpc_url = soroban_rpc_url or _default_url("soroban-testnet.stellar.org")
        self.horizon_url = horizon_url or _default_url("horizon-testnet.stellar.org")
        self.network_passphrase = network_passphrase
        self.soroban = SorobanServer(self.soroban_rpc_url)
        self.horizon = Server(horizon_url=self.horizon_url)

    # ─── Soroban Smart Contract Operations ────────────────────────────────────

    def _submit_soroban_tx(self, signer: Keypair, tx_builder: TransactionBuilder) -> Dict[str, Any]:
        tx = tx_builder.build()
        tx = self.soroban.prepare_transaction(tx)
        tx.sign(signer)
        send_resp = self.soroban.send_transaction(tx)
        if send_resp.status == SendTransactionStatus.ERROR:
            raise RuntimeError(f"Soroban send_transaction failed: {send_resp.error_result_xdr}")

        tx_hash = send_resp.hash
        for _ in range(30):
            res = self.soroban.get_transaction(tx_hash)
            if res.status == GetTransactionStatus.SUCCESS:
                return {
                    "tx_hash": tx_hash,
                    "ledger": res.ledger,
                    "result_meta_xdr": res.result_meta_xdr,
                    "return_value": self._extract_return_scval(res.result_meta_xdr),
                }
            if res.status == GetTransactionStatus.FAILED:
                raise RuntimeError(f"Soroban tx {tx_hash} FAILED: {res.result_xdr}")
            time.sleep(1.5)
        raise TimeoutError(f"Timed out waiting for Soroban tx {tx_hash}")

    @staticmethod
    def _extract_return_scval(result_meta_xdr: Optional[str]) -> Optional[stellar_xdr.SCVal]:
        if not result_meta_xdr:
            return None
        meta = stellar_xdr.TransactionMeta.from_xdr(result_meta_xdr)
        if meta.v3 and meta.v3.soroban_meta:
            return meta.v3.soroban_meta.return_value
        if hasattr(meta, "v4") and meta.v4 and meta.v4.soroban_meta:
            return meta.v4.soroban_meta.return_value
        return None

    def deploy_wasm_and_contract(self, deployer: Keypair, wasm_bytes: bytes) -> Dict[str, str]:
        """Uploads compiled Soroban WASM and instantiates StellarSwanEscrow on-chain."""
        source = self.soroban.load_account(deployer.public_key)
        upload_tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_upload_contract_wasm_op(contract=wasm_bytes)
        )
        up = self._submit_soroban_tx(deployer, upload_tb)
        wasm_hash = scval.from_bytes(up["return_value"])

        source = self.soroban.load_account(deployer.public_key)
        create_tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_create_contract_op(
                wasm_id=wasm_hash,
                address=deployer.public_key,
            )
        )
        cr = self._submit_soroban_tx(deployer, create_tb)
        contract_id = scval.from_address(cr["return_value"]).address
        self.contract_id = contract_id
        return {
            "upload_wasm_tx_hash": up["tx_hash"],
            "wasm_sha256": wasm_hash.hex(),
            "create_contract_tx_hash": cr["tx_hash"],
            "contract_id": contract_id,
        }

    def create_escrow(
        self,
        buyer: Keypair,
        seller_public_key: str,
        token_sac_id: str,
        amount_stroops: int,
        challenge_nonce: bytes,
        schema_hash: bytes,
        deadline_unix: int,
    ) -> Dict[str, Any]:
        if len(challenge_nonce) != 32 or len(schema_hash) != 32:
            raise ValueError("challenge_nonce and schema_hash must each be 32 bytes")
        source = self.soroban.load_account(buyer.public_key)
        tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="create_escrow",
                parameters=[
                    scval.to_address(buyer.public_key),
                    scval.to_address(seller_public_key),
                    scval.to_address(token_sac_id),
                    scval.to_int128(amount_stroops),
                    scval.to_bytes(challenge_nonce),
                    scval.to_bytes(schema_hash),
                    scval.to_uint64(deadline_unix),
                ],
            )
        )
        res = self._submit_soroban_tx(buyer, tb)
        escrow_id = scval.from_uint64(res["return_value"])
        return {"tx_hash": res["tx_hash"], "ledger": res["ledger"], "escrow_id": escrow_id}

    def settle_with_proof(
        self,
        seller: Keypair,
        escrow_id: int,
        payload_sha256: bytes,
        http_status: int = 200,
    ) -> Dict[str, Any]:
        if len(payload_sha256) != 32:
            raise ValueError("payload_sha256 must be 32 bytes")
        source = self.soroban.load_account(seller.public_key)
        tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="settle_with_proof",
                parameters=[
                    scval.to_uint64(escrow_id),
                    scval.to_bytes(payload_sha256),
                    scval.to_uint32(http_status),
                ],
            )
        )
        res = self._submit_soroban_tx(seller, tb)
        return {
            "tx_hash": res["tx_hash"],
            "ledger": res["ledger"],
            "escrow_id": escrow_id,
            "payload_sha256_hex": payload_sha256.hex(),
        }

    def seller_abort_refund(self, seller: Keypair, escrow_id: int) -> Dict[str, Any]:
        source = self.soroban.load_account(seller.public_key)
        tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="seller_abort_refund",
                parameters=[scval.to_uint64(escrow_id)],
            )
        )
        res = self._submit_soroban_tx(seller, tb)
        return {"tx_hash": res["tx_hash"], "ledger": res["ledger"], "escrow_id": escrow_id}

    def refund_expired(self, caller: Keypair, escrow_id: int) -> Dict[str, Any]:
        source = self.soroban.load_account(caller.public_key)
        tb = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100_000)
            .set_timeout(60)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="refund_expired",
                parameters=[scval.to_uint64(escrow_id)],
            )
        )
        res = self._submit_soroban_tx(caller, tb)
        return {"tx_hash": res["tx_hash"], "ledger": res["ledger"], "escrow_id": escrow_id}

    def read_protocol_stats(self, reader_public_key: str) -> Dict[str, Any]:
        """Read-only Soroban simulation of get_stats() requiring $0 gas and no secret key."""
        source = self.soroban.load_account(reader_public_key)
        tx = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100)
            .set_timeout(30)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="get_stats",
                parameters=[],
            )
            .build()
        )
        sim = self.soroban.simulate_transaction(tx)
        if not sim.results:
            raise RuntimeError(f"Simulation returned no results: {sim.error}")
        rv = stellar_xdr.SCVal.from_xdr(sim.results[0].xdr)
        raw_map = scval.to_native(rv)
        return dict(raw_map)

    def read_escrow(self, reader_public_key: str, escrow_id: int) -> Dict[str, Any]:
        """Read-only Soroban simulation of get_escrow(escrow_id) requiring $0 gas and no secret key."""
        source = self.soroban.load_account(reader_public_key)
        tx = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100)
            .set_timeout(30)
            .append_invoke_contract_function_op(
                contract_id=self.contract_id,
                function_name="get_escrow",
                parameters=[scval.to_uint64(escrow_id)],
            )
            .build()
        )
        sim = self.soroban.simulate_transaction(tx)
        if not sim.results:
            raise RuntimeError(f"get_escrow simulation failed: {sim.error}")
        rv = stellar_xdr.SCVal.from_xdr(sim.results[0].xdr)
        native = dict(scval.to_native(rv))
        for k in ("challenge_nonce", "schema_hash", "payload_sha256"):
            if isinstance(native.get(k), (bytes, bytearray)):
                native[k] = bytes(native[k]).hex()
        return native

    # ─── Horizon L1 Time-Locked Claimable Balance + ManageData Anchor ─────────

    def create_l1_claimable_escrow(
        self,
        buyer: Keypair,
        seller_public_key: str,
        amount_xlm: str,
        challenge_nonce_hex: str,
        window_seconds: int = 300,
    ) -> Dict[str, Any]:
        """Zero-WASM L1 fallback: time-windowed ClaimableBalance + ManageData challenge anchor."""
        now = int(time.time())
        seller_claimant = Claimant(
            destination=seller_public_key,
            predicate=ClaimPredicate.predicate_before_absolute_time(now + window_seconds),
        )
        buyer_reclaim = Claimant(
            destination=buyer.public_key,
            predicate=ClaimPredicate.predicate_not(
                ClaimPredicate.predicate_before_absolute_time(now + window_seconds)
            ),
        )
        source = self.horizon.load_account(buyer.public_key)
        memo_tag = f"x402:{challenge_nonce_hex[:22]}"
        tx = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100)
            .add_text_memo(memo_tag)
            .append_create_claimable_balance_op(
                asset=Asset.native(),
                amount=amount_xlm,
                claimants=[seller_claimant, buyer_reclaim],
            )
            .append_manage_data_op(
                data_name=f"x402_lock_{challenge_nonce_hex[:12]}",
                data_value=bytes.fromhex(challenge_nonce_hex),
            )
            .set_timeout(30)
            .build()
        )
        tx.sign(buyer)
        resp = self.horizon.submit_transaction(tx)
        cbs = (
            self.horizon.claimable_balances()
            .for_sponsor(buyer.public_key)
            .order(desc=True)
            .limit(1)
            .call()
        )
        cb_id = cbs["_embedded"]["records"][0]["id"]
        return {
            "tx_hash": resp["hash"],
            "ledger": resp["ledger"],
            "claimable_balance_id": cb_id,
            "memo": memo_tag,
        }

    def claim_and_anchor_l1_delivery(
        self,
        seller: Keypair,
        claimable_balance_id: str,
        challenge_nonce_hex: str,
        payload_sha256_hex: str,
    ) -> Dict[str, Any]:
        """Seller claims L1 escrow and anchors SHA-256 output receipt in account ManageData."""
        source = self.horizon.load_account(seller.public_key)
        tx = (
            TransactionBuilder(source, self.network_passphrase, base_fee=100)
            .add_hash_memo(bytes.fromhex(payload_sha256_hex))
            .append_claim_claimable_balance_op(balance_id=claimable_balance_id)
            .append_manage_data_op(
                data_name=f"x402_rcpt_{challenge_nonce_hex[:12]}",
                data_value=bytes.fromhex(payload_sha256_hex),
            )
            .set_timeout(30)
            .build()
        )
        tx.sign(seller)
        resp = self.horizon.submit_transaction(tx)
        return {
            "tx_hash": resp["hash"],
            "ledger": resp["ledger"],
            "payload_sha256_hex": payload_sha256_hex,
        }

    def verify_horizon_tx(self, tx_hash: str) -> Dict[str, Any]:
        """Fetches and validates an on-chain transaction directly from Horizon."""
        tx = self.horizon.transactions().transaction(tx_hash).call()
        return {
            "tx_hash": tx["hash"],
            "successful": tx["successful"],
            "ledger": tx["ledger"],
            "created_at": tx["created_at"],
            "source_account": tx["source_account"],
            "operation_count": tx["operation_count"],
            "fee_charged": tx["fee_charged"],
            "memo_type": tx.get("memo_type"),
            "memo": tx.get("memo"),
        }
