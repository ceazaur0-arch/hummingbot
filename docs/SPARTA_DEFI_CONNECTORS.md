# SPARTA DeFi integrations for Hummingbot

This branch is a separate Hummingbot Client workstream. It is not part of the SPARTA spot Gateway connector PR #780.

## Verified SPARTA provider capabilities

The SPARTA provider API branch `feat/sparta-bot-provider-api-final` currently exposes:

### Perpetuals
- Solana Jupiter Perps operation builder: `POST /api/v1/defi/solana/jupiter/perps/operate`.
- Solana market statistics and candles through the read-only DeFi manifest.
- Solana wallet positions, limit orders and trade history are being added to the authenticated read-only manifest in SPARTA provider PR #32.
- EVM GMX V2 market and wallet-position reads exist for Arbitrum (42161) and Avalanche (43114).
- EVM GMX V2 order preparation, EIP-712 typed-data signing handoff, relay submission and order-status polling are implemented in the SPARTA web application using `@gmx-io/sdk/v2`, but are **not yet exposed as authenticated partner endpoints**.

### Lending
- Solana Kamino: unsigned deposit, withdraw, borrow and repay transaction builder.
- Solana Jupiter Earn: unsigned deposit and withdraw transaction builder.
- Solana Jupiter Borrow: unsigned deposit, withdraw, borrow and repay transaction builder.
- EVM Aave V3: unsigned ordered call list on chain IDs 1, 10, 137, 42161, 43114 and 8453. The provider marks `atomicRequired: true`.
- EVM Venus: unsigned ordered call list on BNB Chain (56). The provider marks `atomicRequired: true`.
- Solana Kamino/Jupiter and EVM market reads exist. Wallet-position reads are being added to the partner manifest in SPARTA provider PR #32.

The partner API never signs or broadcasts transactions. Solana operations return unsigned transactions. EVM lending returns calls that must be executed as one atomic wallet batch. The API key is a partner credential and must never be treated as a user signing key.

## Hummingbot architecture boundary

- **Spot swaps:** Hummingbot Gateway Router connector, separate from this branch.
- **Perpetuals:** A native Hummingbot Client derivative connector is required. It must implement market data/order book semantics, funding, account state, positions, order submission, cancellation, fills, status reconciliation and risk checks.
- **Lending:** A custom Hummingbot Client strategy/provider adapter is required. Gateway does not define a generic lending connector. The adapter must track supply/debt positions and health factors, and it must support atomic EVM call execution.

## Work in this branch

- Authenticated SPARTA API client for verified DeFi market, position and unsigned-operation routes.
- Initial API contract tests.
- This file documents the provider contract and release gates.

**This is not yet a completed perps connector or lending strategy adapter.** It must not be presented to Hummingbot maintainers as production-ready.

## Blocking work before maintainer submission

1. **Solana perps connector:** Build an actual Hummingbot `PerpetualDerivativePyBase` implementation and data source. Do not fabricate an order book from indicative prices. Use Jupiter Perps mark/candle data only for supported market data, and explicitly gate strategies until a defensible executable price/depth model is available. Add local Solana signing, broadcast, signature confirmation, position/order/trade reconciliation, fee accounting and liquidation/risk checks.
2. **EVM GMX partner API:** Add authenticated partner endpoints to SPARTA for market/order preparation, typed-data payload, signed order relay submission, idempotency and order-status reconciliation. The existing first-party browser flow is not an API contract for external bot platforms. The Python connector must sign typed data locally and never send private keys to SPARTA.
3. **Lending strategy adapter:** Implement local Solana transaction signing and confirmation, plus EVM atomic batch execution. EVM Aave/Venus calls must fail closed unless the configured signer can guarantee one atomic batch; sequential independent transactions are not an acceptable substitute. Track positions and health factors after every confirmed action.
4. **Tests:** Add deterministic unit tests, mocked provider-contract tests, signer/serialization tests, duplicate-submit and timeout tests, liquidation/health-factor guard tests, and devnet/testnet end-to-end tests where supported. Run the Hummingbot test suite and type/lint checks.
5. **Registration and docs:** Register the derivative connector with Hummingbot Client's connector/config discovery and document the custom lending strategy. Keep unsupported networks/actions disabled.

## Security and execution invariants

- Never send private keys or seed phrases to SPARTA.
- Never broadcast an unsigned operation.
- Never count a quote, unsigned transaction, failed transaction or unconfirmed relay as executed volume.
- Never submit an uncertain transaction/order a second time until the original request is reconciled.
- Verify chain/network, signer address, approved program/contract targets, token, amount, allowance, fee recipients and minimum output before signing.
- Do not bypass the EVM `atomicRequired` response. If atomic execution is unavailable, do not send any call.
- Enforce collateral and health-factor constraints before borrow, withdraw or position increases.
- Keep perps, lending and spot-swap support separately advertised.

## Submission status

Branch: `feat/sparta-defi-connectors`

No Hummingbot Client PR has been opened. This branch contains API groundwork and tests only. A maintainer merge must be the final step **after** the implementation and automated checks are complete; it is not the only remaining step today.
