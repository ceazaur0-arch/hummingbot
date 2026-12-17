# SPARTA DeFi integrations for Hummingbot

This branch is a separate Hummingbot Client workstream. It is not part of the SPARTA spot Gateway connector PR #780.

## Verified SPARTA provider capabilities

The SPARTA provider API branch `feat/sparta-bot-provider-api-final` currently exposes:

### Perpetuals
- Solana Jupiter Perps operation builder: `POST /api/v1/defi/solana/jupiter/perps/operate`.
- Solana market statistics and candles through the read-only DeFi manifest.
- Solana wallet positions, limit orders and trade history are being added to the authenticated read-only manifest in SPARTA provider PR #32.
- EVM GMX V2 market and wallet-position reads exist for Arbitrum (42161) and Avalanche (43114).
- EVM GMX V2 now has authenticated partner endpoints: `GET /api/v1/defi/evm/gmx/markets`, `GET /positions`, `POST /prepare-order`, `POST /submit-order`, and `GET /order-status` under `/api/v1/defi/evm/gmx/`.
- Order preparation returns GMX Express EIP-712 typed data. Hummingbot signs locally; SPARTA never receives private keys. Relay submission is scoped to the partner API key, prepared request ID, wallet and chain, and has a one-time submission guard.
- GMX position increases require two confirmed USDC fee transfers: 65% to the configured partner wallet and 35% to the SPARTA perps fee wallet. SPARTA verifies both on-chain transfer logs before relaying the signed order. Position decreases do not incur this opening fee.

### Lending
- Solana Kamino: unsigned deposit, withdraw, borrow and repay transaction builder.
- Solana Jupiter Earn: unsigned deposit and withdraw transaction builder.
- Solana Jupiter Borrow: unsigned deposit, withdraw, borrow and repay transaction builder.
- EVM Aave V3: unsigned ordered call list on chain IDs 1, 10, 137, 42161, 43114 and 8453. The provider marks `atomicRequired: true`.
- EVM Venus: unsigned ordered call list on BNB Chain (56). The provider marks `atomicRequired: true`.
- Solana Kamino/Jupiter and EVM market reads exist. Wallet-position reads are being added to the partner manifest in SPARTA provider PR #32.

The partner API never signs transactions or receives private keys. It returns unsigned Solana/EVM operations and can relay locally signed GMX orders after fee verification. Solana operations return unsigned transactions. EVM lending returns calls that must be executed as one atomic wallet batch. The API key is a partner credential and must never be treated as a user signing key.

## Hummingbot architecture boundary

- **Spot swaps:** Hummingbot Gateway Router connector, separate from this branch.
- **Perpetuals:** A native Hummingbot Client derivative connector is required. It must implement market data/order book semantics, funding, account state, positions, order submission, cancellation, fills, status reconciliation and risk checks.
- **Lending:** A custom Hummingbot Client strategy/provider adapter is required. Gateway does not define a generic lending connector. The adapter must track supply/debt positions and health factors, and it must support atomic EVM call execution.

## Work in this branch

- Authenticated SPARTA API client for verified DeFi market, position and unsigned-operation routes, including GMX V2 typed-data preparation, fee-transfer verification handoff, signed relay submission and status polling.
- Initial API contract tests.
- This file documents the provider contract and release gates.

**This is not yet a completed perps connector or lending strategy adapter.** It must not be presented to Hummingbot maintainers as production-ready.

## Blocking work before maintainer submission

1. **Solana perps connector:** Build an actual Hummingbot `PerpetualDerivativePyBase` implementation and data source. Do not fabricate an order book from indicative prices. Use Jupiter Perps mark/candle data only for supported market data, and explicitly gate strategies until a defensible executable price/depth model is available. Add local Solana signing, broadcast, signature confirmation, position/order/trade reconciliation, fee accounting and liquidation/risk checks.
2. **EVM GMX connector execution:** The authenticated SPARTA partner API is now implemented for market/position reads, typed-data order preparation, local-signing handoff, fee verification, relay submission and status polling. Hummingbot still needs to implement the native EVM signer flow: prepare order, locally sign returned EIP-712 data, send and confirm both USDC fee transfers, submit once, and reconcile uncertain status before any retry.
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
