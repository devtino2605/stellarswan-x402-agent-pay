use super::*;
use soroban_sdk::{
    testutils::{Address as _, Ledger},
    token::{Client as TokenClient, StellarAssetClient},
    Address, BytesN, Env,
};

fn setup_env() -> (
    Env,
    StellarSwanEscrowClient<'static>,
    Address,
    Address,
    Address,
    TokenClient<'static>,
) {
    let env = Env::default();
    env.mock_all_auths();
    env.ledger().with_mut(|li| {
        li.timestamp = 1_700_000_000;
    });

    let contract_id = env.register(StellarSwanEscrow, ());
    let client = StellarSwanEscrowClient::new(&env, &contract_id);

    let token_admin = Address::generate(&env);
    let buyer = Address::generate(&env);
    let seller = Address::generate(&env);

    let sac = env.register_stellar_asset_contract_v2(token_admin.clone());
    let token_addr = sac.address();
    let sac_admin = StellarAssetClient::new(&env, &token_addr);
    let token_client = TokenClient::new(&env, &token_addr);

    sac_admin.mint(&buyer, &100_000_000); // 10 XLM in stroops

    (env, client, buyer, seller, token_addr, token_client)
}

#[test]
fn test_create_and_settle_with_proof() {
    let (env, client, buyer, seller, token_addr, token_client) = setup_env();
    let nonce = BytesN::from_array(&env, &[7u8; 32]);
    let schema = BytesN::from_array(&env, &[9u8; 32]);
    let payload_hash = BytesN::from_array(&env, &[0xAB; 32]);

    let id = client.create_escrow(
        &buyer,
        &seller,
        &token_addr,
        &25_000_000,
        &nonce,
        &schema,
        &1_700_000_600,
    );
    assert_eq!(id, 1);
    assert_eq!(token_client.balance(&buyer), 75_000_000);
    assert_eq!(token_client.balance(&seller), 0);

    let settled = client.settle_with_proof(&id, &payload_hash, &200);
    assert_eq!(settled.status, EscrowStatus::Settled);
    assert_eq!(settled.payload_sha256, payload_hash);
    assert_eq!(token_client.balance(&seller), 25_000_000);

    let stats = client.get_stats();
    assert_eq!(stats.total_escrows, 1);
    assert_eq!(stats.total_settled, 1);
    assert_eq!(stats.total_volume_stroops, 25_000_000);
}

#[test]
fn test_nonce_replay_rejected() {
    let (env, client, buyer, seller, token_addr, _) = setup_env();
    let nonce = BytesN::from_array(&env, &[3u8; 32]);
    let schema = BytesN::from_array(&env, &[4u8; 32]);

    client.create_escrow(
        &buyer,
        &seller,
        &token_addr,
        &10_000_000,
        &nonce,
        &schema,
        &1_700_000_300,
    );

    let dup = client.try_create_escrow(
        &buyer,
        &seller,
        &token_addr,
        &10_000_000,
        &nonce,
        &schema,
        &1_700_000_300,
    );
    assert_eq!(dup, Err(Ok(EscrowError::ChallengeNonceReplay)));
}

#[test]
fn test_expired_refund_recovers_buyer_funds() {
    let (env, client, buyer, seller, token_addr, token_client) = setup_env();
    let nonce = BytesN::from_array(&env, &[11u8; 32]);
    let schema = BytesN::from_array(&env, &[12u8; 32]);

    let id = client.create_escrow(
        &buyer,
        &seller,
        &token_addr,
        &40_000_000,
        &nonce,
        &schema,
        &1_700_000_120,
    );

    // Before deadline, refund_expired must fail
    let early = client.try_refund_expired(&id);
    assert_eq!(early, Err(Ok(EscrowError::DeadlineNotReachedForRefund)));

    // Advance ledger past deadline
    env.ledger().with_mut(|li| {
        li.timestamp = 1_700_000_121;
    });

    // Late settle must also fail
    let payload_hash = BytesN::from_array(&env, &[0xCD; 32]);
    let late_settle = client.try_settle_with_proof(&id, &payload_hash, &200);
    assert_eq!(late_settle, Err(Ok(EscrowError::DeadlinePassedCannotSettle)));

    let refunded = client.refund_expired(&id);
    assert_eq!(refunded.status, EscrowStatus::RefundedExpired);
    assert_eq!(token_client.balance(&buyer), 100_000_000);
}

#[test]
fn test_seller_graceful_abort_refund() {
    let (env, client, buyer, seller, token_addr, token_client) = setup_env();
    let nonce = BytesN::from_array(&env, &[21u8; 32]);
    let schema = BytesN::from_array(&env, &[22u8; 32]);

    let id = client.create_escrow(
        &buyer,
        &seller,
        &token_addr,
        &15_000_000,
        &nonce,
        &schema,
        &1_700_000_500,
    );

    let aborted = client.seller_abort_refund(&id);
    assert_eq!(aborted.status, EscrowStatus::RefundedBySeller);
    assert_eq!(aborted.http_status, 503);
    assert_eq!(token_client.balance(&buyer), 100_000_000);
}
