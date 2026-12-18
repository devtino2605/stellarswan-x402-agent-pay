#![no_std]

use soroban_sdk::{
    contract, contracterror, contractimpl, contracttype, symbol_short, token, Address, BytesN, Env,
};

const DAY_IN_LEDGERS: u32 = 17_280;
const INSTANCE_BUMP: u32 = 30 * DAY_IN_LEDGERS;
const INSTANCE_THRESHOLD: u32 = 7 * DAY_IN_LEDGERS;
const PERSISTENT_BUMP: u32 = 30 * DAY_IN_LEDGERS;
const PERSISTENT_THRESHOLD: u32 = 7 * DAY_IN_LEDGERS;

#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum EscrowError {
    InvalidAmount = 1,
    SelfEscrowNotAllowed = 2,
    DeadlineAlreadyExpired = 3,
    ChallengeNonceReplay = 4,
    EscrowNotFound = 5,
    EscrowNotLocked = 6,
    DeadlinePassedCannotSettle = 7,
    DeadlineNotReachedForRefund = 8,
    EmptyPayloadCommitment = 9,
    NonOkHttpStatus = 10,
}

#[contracttype]
#[derive(Copy, Clone, Debug, Eq, PartialEq)]
#[repr(u32)]
pub enum EscrowStatus {
    Locked = 0,
    Settled = 1,
    RefundedExpired = 2,
    RefundedBySeller = 3,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EscrowRecord {
    pub escrow_id: u64,
    pub buyer: Address,
    pub seller: Address,
    pub token: Address,
    pub amount: i128,
    pub challenge_nonce: BytesN<32>,
    pub schema_hash: BytesN<32>,
    pub payload_sha256: BytesN<32>,
    pub created_at: u64,
    pub deadline: u64,
    pub resolved_at: u64,
    pub http_status: u32,
    pub status: EscrowStatus,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProtocolStats {
    pub total_escrows: u64,
    pub total_settled: u64,
    pub total_refunded: u64,
    pub total_volume_stroops: i128,
}

#[contracttype]
pub enum DataKey {
    NextId,
    Stats,
    Escrow(u64),
    NonceUsed(BytesN<32>),
}

#[contract]
pub struct StellarSwanEscrow;

#[contractimpl]
impl StellarSwanEscrow {
    /// Lock SAC tokens (XLM, USDC, PYUSD, etc.) against an HTTP 402 challenge nonce & schema hash.
    pub fn create_escrow(
        env: Env,
        buyer: Address,
        seller: Address,
        token: Address,
        amount: i128,
        challenge_nonce: BytesN<32>,
        schema_hash: BytesN<32>,
        deadline: u64,
    ) -> Result<u64, EscrowError> {
        buyer.require_auth();

        if amount <= 0 {
            return Err(EscrowError::InvalidAmount);
        }
        if buyer == seller {
            return Err(EscrowError::SelfEscrowNotAllowed);
        }
        let now = env.ledger().timestamp();
        if deadline <= now {
            return Err(EscrowError::DeadlineAlreadyExpired);
        }

        let nonce_key = DataKey::NonceUsed(challenge_nonce.clone());
        if env.storage().persistent().has(&nonce_key) {
            return Err(EscrowError::ChallengeNonceReplay);
        }

        env.storage()
            .instance()
            .extend_ttl(INSTANCE_THRESHOLD, INSTANCE_BUMP);

        let escrow_id: u64 = env
            .storage()
            .instance()
            .get(&DataKey::NextId)
            .unwrap_or(1_u64);
        env.storage()
            .instance()
            .set(&DataKey::NextId, &(escrow_id + 1));

        // Pull SAC funds from buyer into contract custody
        let token_client = token::Client::new(&env, &token);
        token_client.transfer(&buyer, &env.current_contract_address(), &amount);

        let zero_hash = BytesN::from_array(&env, &[0u8; 32]);
        let record = EscrowRecord {
            escrow_id,
            buyer: buyer.clone(),
            seller: seller.clone(),
            token: token.clone(),
            amount,
            challenge_nonce: challenge_nonce.clone(),
            schema_hash,
            payload_sha256: zero_hash,
            created_at: now,
            deadline,
            resolved_at: 0,
            http_status: 0,
            status: EscrowStatus::Locked,
        };

        let esc_key = DataKey::Escrow(escrow_id);
        env.storage().persistent().set(&esc_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&esc_key, PERSISTENT_THRESHOLD, PERSISTENT_BUMP);

        env.storage().persistent().set(&nonce_key, &escrow_id);
        env.storage()
            .persistent()
            .extend_ttl(&nonce_key, PERSISTENT_THRESHOLD, PERSISTENT_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.total_escrows += 1;
        env.storage().instance().set(&DataKey::Stats, &stats);

        env.events().publish(
            (symbol_short!("x402_esc"), symbol_short!("created")),
            (escrow_id, buyer, seller, amount, deadline),
        );

        Ok(escrow_id)
    }

    /// Seller settles escrow atomically by committing the SHA-256 hash of the HTTP 200 payload.
    pub fn settle_with_proof(
        env: Env,
        escrow_id: u64,
        payload_sha256: BytesN<32>,
        http_status: u32,
    ) -> Result<EscrowRecord, EscrowError> {
        let esc_key = DataKey::Escrow(escrow_id);
        let mut record: EscrowRecord = env
            .storage()
            .persistent()
            .get(&esc_key)
            .ok_or(EscrowError::EscrowNotFound)?;

        if record.status != EscrowStatus::Locked {
            return Err(EscrowError::EscrowNotLocked);
        }

        record.seller.require_auth();

        let now = env.ledger().timestamp();
        if now > record.deadline {
            return Err(EscrowError::DeadlinePassedCannotSettle);
        }
        if http_status != 200 {
            return Err(EscrowError::NonOkHttpStatus);
        }
        let zero_hash = BytesN::from_array(&env, &[0u8; 32]);
        if payload_sha256 == zero_hash {
            return Err(EscrowError::EmptyPayloadCommitment);
        }

        env.storage()
            .instance()
            .extend_ttl(INSTANCE_THRESHOLD, INSTANCE_BUMP);

        let token_client = token::Client::new(&env, &record.token);
        token_client.transfer(
            &env.current_contract_address(),
            &record.seller,
            &record.amount,
        );

        record.payload_sha256 = payload_sha256.clone();
        record.http_status = http_status;
        record.resolved_at = now;
        record.status = EscrowStatus::Settled;

        env.storage().persistent().set(&esc_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&esc_key, PERSISTENT_THRESHOLD, PERSISTENT_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.total_settled += 1;
        stats.total_volume_stroops += record.amount;
        env.storage().instance().set(&DataKey::Stats, &stats);

        env.events().publish(
            (symbol_short!("x402_esc"), symbol_short!("settled")),
            (escrow_id, record.seller.clone(), record.amount, payload_sha256),
        );

        Ok(record)
    }

    /// Graceful seller abort before deadline: refunds 100% of funds to buyer on upstream failure.
    pub fn seller_abort_refund(env: Env, escrow_id: u64) -> Result<EscrowRecord, EscrowError> {
        let esc_key = DataKey::Escrow(escrow_id);
        let mut record: EscrowRecord = env
            .storage()
            .persistent()
            .get(&esc_key)
            .ok_or(EscrowError::EscrowNotFound)?;

        if record.status != EscrowStatus::Locked {
            return Err(EscrowError::EscrowNotLocked);
        }

        record.seller.require_auth();

        env.storage()
            .instance()
            .extend_ttl(INSTANCE_THRESHOLD, INSTANCE_BUMP);

        let token_client = token::Client::new(&env, &record.token);
        token_client.transfer(
            &env.current_contract_address(),
            &record.buyer,
            &record.amount,
        );

        record.resolved_at = env.ledger().timestamp();
        record.http_status = 503;
        record.status = EscrowStatus::RefundedBySeller;

        env.storage().persistent().set(&esc_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&esc_key, PERSISTENT_THRESHOLD, PERSISTENT_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.total_refunded += 1;
        env.storage().instance().set(&DataKey::Stats, &stats);

        env.events().publish(
            (symbol_short!("x402_esc"), symbol_short!("aborted")),
            (escrow_id, record.buyer.clone(), record.amount),
        );

        Ok(record)
    }

    /// Keeper-safe timeout recovery: once ledger timestamp > deadline, returns 100% strictly to buyer.
    pub fn refund_expired(env: Env, escrow_id: u64) -> Result<EscrowRecord, EscrowError> {
        let esc_key = DataKey::Escrow(escrow_id);
        let mut record: EscrowRecord = env
            .storage()
            .persistent()
            .get(&esc_key)
            .ok_or(EscrowError::EscrowNotFound)?;

        if record.status != EscrowStatus::Locked {
            return Err(EscrowError::EscrowNotLocked);
        }

        let now = env.ledger().timestamp();
        if now <= record.deadline {
            return Err(EscrowError::DeadlineNotReachedForRefund);
        }

        env.storage()
            .instance()
            .extend_ttl(INSTANCE_THRESHOLD, INSTANCE_BUMP);

        let token_client = token::Client::new(&env, &record.token);
        token_client.transfer(
            &env.current_contract_address(),
            &record.buyer,
            &record.amount,
        );

        record.resolved_at = now;
        record.http_status = 408;
        record.status = EscrowStatus::RefundedExpired;

        env.storage().persistent().set(&esc_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&esc_key, PERSISTENT_THRESHOLD, PERSISTENT_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.total_refunded += 1;
        env.storage().instance().set(&DataKey::Stats, &stats);

        env.events().publish(
            (symbol_short!("x402_esc"), symbol_short!("expired")),
            (escrow_id, record.buyer.clone(), record.amount),
        );

        Ok(record)
    }

    pub fn get_escrow(env: Env, escrow_id: u64) -> Result<EscrowRecord, EscrowError> {
        env.storage()
            .persistent()
            .get(&DataKey::Escrow(escrow_id))
            .ok_or(EscrowError::EscrowNotFound)
    }

    pub fn get_stats(env: Env) -> ProtocolStats {
        Self::load_stats(&env)
    }

    fn load_stats(env: &Env) -> ProtocolStats {
        env.storage()
            .instance()
            .get(&DataKey::Stats)
            .unwrap_or(ProtocolStats {
                total_escrows: 0,
                total_settled: 0,
                total_refunded: 0,
                total_volume_stroops: 0,
            })
    }
}

#[cfg(test)]
mod test;
