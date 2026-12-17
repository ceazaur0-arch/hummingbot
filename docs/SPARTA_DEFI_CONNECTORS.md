# SPARTA DeFi integrations for Hummingbot

This branch is the separate Client-side workstream. It must not be confused with the SPARTA spot Router connector in Hummingbot Gateway PR #780.

## Scope

Build two independently testable integrations:

1. **SPARTA perpetuals** — a Hummingbot Client derivative connector. It must implement market discovery, order-book/price data, order creation and cancellation, fills, balances, positions, leverage/margin, funding, liquidation/risk state, user-stream or reliable polling, and transaction reconciliation.
2. **SPARTA lending** — a separate Hummingbot strategy/provider adapter. Hummingbot Gateway has no generic lending connector type, so lending must not be misrepresented as a Gateway connector. The adapter must expose supported supply, withdraw, borrow, repay, position and health/risk operations to a custom Hummingbot strategy.

## Existing SPARTA provider API surface (from SPARTA provider API branch)

All partner endpoints require the server-side `x-api-key`. The API key is a partner credential, never a wallet private key.

### Solana

- Jupiter Perps operation builder: `POST /api/v1/defi/solana/jupiter/perps/operate`
- Kamino lending: `POST /api/v1/defi/solana/kamino/operate`
- Jupiter Earn: `POST /api/v1/defi/solana/jupiter/earn/operate`
- Jupiter Borrow: `POST /api/v1/defi/solana/jupiter/borrow/operate`

These return unsigned Solana transactions. The operator's Solana signer must sign locally; the connector must validate the returned payer, required signer set, approved programs, fee transfers, simulation result and transaction expiry before broadcast.

### EVM lending

- Aave V3: `POST /api/v1/defi/evm/aave/operate`
- Venus: `POST /api/v1/defi/evm/venus/operate`

These return unsigned EVM call lists. Where `requiresAtomicBatch` is true, the complete call list must be executed atomically. Never execute only the lending call or only the fee calls. The integration must validate chain ID, targets, selectors, token approvals, amounts, fee recipients and simulation before requesting a wallet signature.

### EVM perpetuals — missing partner execution surface

SPARTA's web application currently uses GMX V2 SDK order preparation, EIP-712 signing and Express relay submission on Arbitrum and Avalanche. The provider API branch exposes GMX market/position reads, but it does **not** yet expose a complete authenticated GMX partner order-preparation/status API. Do not claim EVM GMX perps are integrated until this is added and verified.

Solana Velocity perps are also not currently exposed as a partner operation endpoint; the current partner perps action is Jupiter Perps.

## Hummingbot architecture boundary

- Gateway PR #780 remains spot swaps only (EVM and Solana).
- Perpetuals belong in Hummingbot Client's derivative connector architecture, not Gateway's Router registration.
- Lending is a separate custom strategy/provider adapter; it is not a standard Gateway connector category.
- The Hummingbot Client connector must never send private keys to SPARTA. It must sign locally and use idempotency/reconciliation to avoid duplicate orders or transactions.

## Release gates

Do not mark either integration production-ready until:

- API schemas and supported networks are confirmed against the SPARTA provider implementation.
- Signing and broadcast are local to the operator-controlled wallet.
- Market/account state is reconciled with on-chain receipts and protocol state.
- Duplicate submission, timeout, pending, partial fill, cancellation and reverted-transaction paths are tested.
- Lending health-factor / collateral checks are enforced before signing.
- Fees are included exactly once, and failed/unsigned actions are never counted as executed volume.
- Unit tests, connector tests and end-to-end tests pass on supported networks.
- Documentation lists actual network/protocol support and explicit exclusions.

## Current status

This file records the verified integration contract and blockers. It is not itself a completed connector. The branch must add the actual derivative connector, lending adapter, tests and documentation before a maintainer-ready pull request is opened.
