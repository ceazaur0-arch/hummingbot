"""Authenticated client for SPARTA's protocol-specific DeFi operation builders.

This module only discovers markets and prepares unsigned operations. It never
signs, broadcasts, or treats an unsigned operation as an executed trade.
"""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any, Dict, Mapping, Optional
from urllib.parse import quote, urlparse

import aiohttp


class SpartaDefiAPIError(IOError):
    """Raised when SPARTA rejects a DeFi request or returns an invalid payload."""


class SpartaDefiAPI:
    SOLANA_ASSETS = {"SOL", "BTC", "ETH"}
    SOLANA_LENDING = {"kamino", "jupiter/earn", "jupiter/borrow"}
    SOLANA_PERPS = {"jupiter/perps"}
    EVM_LENDING = {"aave", "venus"}
    EVM_GMX_CHAIN_IDS = {42161, 43114}

    def __init__(
        self,
        base_url: str,
        api_key: str,
        session: Optional[aiohttp.ClientSession] = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("SPARTA base_url must be an absolute HTTP(S) URL.")
        if not re.fullmatch(r"spk_[A-Za-z0-9_-]{20,80}", api_key or ""):
            raise ValueError("A valid SPARTA partner API key is required.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._session = session
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        body: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self._base_url}{path}"
        headers = {"Accept": "application/json", "x-api-key": self._api_key}
        owns_session = self._session is None
        session = self._session or aiohttp.ClientSession(timeout=self._timeout)
        try:
            async with session.request(
                method,
                url,
                params=params,
                json=dict(body) if body is not None else None,
                headers=headers,
                timeout=self._timeout,
            ) as response:
                payload = await response.json(content_type=None)
                if response.status < 200 or response.status >= 300:
                    detail = payload.get("error") if isinstance(payload, dict) else None
                    raise SpartaDefiAPIError(
                        str(detail or f"SPARTA DeFi request failed with HTTP {response.status}.")
                    )
                if not isinstance(payload, dict):
                    raise SpartaDefiAPIError("SPARTA returned a non-object DeFi response.")
                return payload
        finally:
            if owns_session:
                await session.close()

    async def discover(self) -> Dict[str, Any]:
        """Fetch the public provider manifest; this does not enable trading."""
        url = f"{self._base_url}/api/v1/discovery"
        async with aiohttp.ClientSession(timeout=self._timeout) as session:
            async with session.get(url, headers={"Accept": "application/json"}) as response:
                payload = await response.json(content_type=None)
                if response.status < 200 or response.status >= 300:
                    raise SpartaDefiAPIError(f"SPARTA discovery failed with HTTP {response.status}.")
                if not isinstance(payload, dict):
                    raise SpartaDefiAPIError("SPARTA discovery returned an invalid response.")
                return payload

    async def get_solana_perps_market(self, asset: str) -> Dict[str, Any]:
        symbol = asset.upper()
        if symbol not in self.SOLANA_ASSETS:
            raise ValueError("SPARTA Solana perps currently allow SOL, BTC and ETH market lookups.")
        return await self._request("GET", f"/api/v1/defi/perps/solana/market/{quote(symbol)}")

    async def get_solana_perps_candles(
        self, asset: str, resolution: str = "5m"
    ) -> Dict[str, Any]:
        symbol = asset.upper()
        if symbol not in self.SOLANA_ASSETS:
            raise ValueError("SPARTA Solana perps currently allow SOL, BTC and ETH market lookups.")
        if resolution not in {"1m", "5m", "15m", "1h", "4h", "1d"}:
            raise ValueError("Unsupported SPARTA Solana perps candle resolution.")
        return await self._request(
            "GET",
            f"/api/v1/defi/perps/solana/candles/{quote(symbol)}",
            params={"resolution": resolution},
        )

    async def get_solana_perps_positions(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/perps/solana/positions", params={"walletAddress": wallet}
        )

    async def get_solana_perps_orders(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/perps/solana/orders", params={"walletAddress": wallet}
        )

    async def get_solana_perps_trades(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/perps/solana/trades", params={"walletAddress": wallet}
        )

    async def get_evm_perps_markets(self, chain_id: int) -> Dict[str, Any]:
        if chain_id not in self.EVM_GMX_CHAIN_IDS:
            raise ValueError("SPARTA GMX V2 market data is available on Arbitrum and Avalanche only.")
        return await self._request(
            "GET", "/api/v1/defi/evm/gmx/markets", params={"chainId": chain_id}
        )

    async def get_evm_perps_positions(self, chain_id: int, address: str) -> Dict[str, Any]:
        if chain_id not in self.EVM_GMX_CHAIN_IDS:
            raise ValueError("SPARTA GMX V2 positions are available on Arbitrum and Avalanche only.")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", address or ""):
            raise ValueError("A valid EVM wallet address is required.")
        return await self._request(
            "GET",
            "/api/v1/defi/evm/gmx/positions",
            params={"chainId": chain_id, "address": address},
        )

    async def prepare_evm_gmx_order(self, request: Mapping[str, Any]) -> Dict[str, Any]:
        """Prepare a GMX V2 Express order; returned EIP-712 data must be signed locally."""
        self._validate_operation_request(request)
        chain_id = request.get("chainId")
        from_address = request.get("from")
        if chain_id not in self.EVM_GMX_CHAIN_IDS:
            raise ValueError("GMX V2 orders are available on Arbitrum and Avalanche only.")
        if not isinstance(from_address, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", from_address):
            raise ValueError("A valid EVM from wallet is required.")
        if request.get("kind") not in {"increase", "decrease"}:
            raise ValueError("GMX order kind must be increase or decrease.")
        if request.get("direction") not in {"long", "short"}:
            raise ValueError("GMX direction must be long or short.")
        if not isinstance(request.get("symbol"), str) or not request["symbol"].strip():
            raise ValueError("A GMX market symbol is required.")
        if not isinstance(request.get("sizeUsd"), str) or not re.fullmatch(r"\d{1,78}", request["sizeUsd"]) or int(request["sizeUsd"]) <= 0:
            raise ValueError("sizeUsd must be a positive integer in GMX USD-30 units.")
        if request["kind"] == "increase":
            if request.get("collateralToken") != "USDC":
                raise ValueError("GMX increase orders currently require USDC collateral.")
            if not isinstance(request.get("collateralAmount"), str) or not re.fullmatch(r"\d{1,78}", request["collateralAmount"]) or int(request["collateralAmount"]) <= 0:
                raise ValueError("collateralAmount must be positive USDC base units.")
        result = await self._request(
            "POST", "/api/v1/defi/evm/gmx/prepare-order", body=request
        )
        payload = result.get("payload")
        if (
            result.get("payloadType") != "typed-data"
            or not isinstance(payload, Mapping)
            or not isinstance(payload.get("batchParams"), Mapping)
            or not isinstance(payload.get("relayParams"), Mapping)
            or not isinstance(result.get("requestId"), str)
            or not isinstance(result.get("idempotencyKey"), str)
            or result.get("chainId") != chain_id
            or str(result.get("from", "")).lower() != from_address.lower()
        ):
            raise SpartaDefiAPIError("SPARTA returned an incomplete or mismatched GMX typed-data preparation.")
        fee = result.get("feePayment")
        fee_calls = fee.get("calls") if isinstance(fee, Mapping) else None
        if request["kind"] == "increase":
            if (
                not isinstance(fee, Mapping)
                or fee.get("requiredBeforeSubmit") is not True
                or not isinstance(fee.get("token"), str)
                or not re.fullmatch(r"0x[0-9a-fA-F]{40}", fee["token"])
                or not isinstance(fee_calls, list)
                or len(fee_calls) != 2
                or any(
                    not isinstance(call, Mapping)
                    or not isinstance(call.get("to"), str)
                    or call["to"].lower() != fee["token"].lower()
                    or not isinstance(call.get("data"), str)
                    or not re.fullmatch(r"0xa9059cbb[0-9a-fA-F]{128}", call["data"])
                    for call in fee_calls
                )
            ):
                raise SpartaDefiAPIError("SPARTA did not return the two required partner/SPARTA fee transfers.")
        elif fee is not None:
            raise SpartaDefiAPIError("SPARTA unexpectedly attached a fee to a GMX decrease order.")
        return result

    async def submit_evm_gmx_order(
        self, chain_id: int, from_address: str, request_id: str, signature: str, fee_tx_hashes: list[str]
    ) -> Dict[str, Any]:
        """Relay a locally generated EIP-712 signature; private keys are never sent."""
        if chain_id not in self.EVM_GMX_CHAIN_IDS:
            raise ValueError("GMX V2 orders are available on Arbitrum and Avalanche only.")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", from_address or ""):
            raise ValueError("A valid EVM from wallet is required.")
        if not isinstance(request_id, str) or not request_id or len(request_id) > 160:
            raise ValueError("A valid GMX requestId is required.")
        if not re.fullmatch(r"0x[0-9a-fA-F]{130}", signature or ""):
            raise ValueError("A 65-byte EIP-712 signature is required.")
        if not isinstance(fee_tx_hashes, list) or len(fee_tx_hashes) not in {0, 2} or any(not re.fullmatch(r"0x[0-9a-fA-F]{64}", h or "") for h in fee_tx_hashes) or (len(fee_tx_hashes) == 2 and fee_tx_hashes[0].lower() == fee_tx_hashes[1].lower()):
            raise ValueError("Provide no fee hashes for a decrease or two distinct confirmed fee-transfer hashes for an increase.")
        return await self._request(
            "POST",
            "/api/v1/defi/evm/gmx/submit-order",
            body={"chainId": chain_id, "from": from_address, "requestId": request_id, "signature": signature, "feeTxHashes": fee_tx_hashes},
        )

    async def get_evm_gmx_order_status(self, chain_id: int, request_id: str) -> Dict[str, Any]:
        if chain_id not in self.EVM_GMX_CHAIN_IDS:
            raise ValueError("GMX V2 order status is available on Arbitrum and Avalanche only.")
        if not isinstance(request_id, str) or not request_id or len(request_id) > 160:
            raise ValueError("A valid GMX requestId is required.")
        return await self._request(
            "GET", "/api/v1/defi/evm/gmx/order-status",
            params={"chainId": chain_id, "requestId": request_id},
        )

    async def get_kamino_markets(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v1/defi/lend/kamino/markets")

    async def get_kamino_reserves(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v1/defi/lend/kamino/reserves")

    async def get_kamino_positions(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/lend/kamino/positions", params={"wallet": wallet}
        )

    async def get_jupiter_earn_tokens(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v1/defi/lend/jupiter/earn-tokens")

    async def get_jupiter_earn_positions(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/lend/jupiter/earn-positions", params={"wallet": wallet}
        )

    async def get_jupiter_borrow_vaults(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v1/defi/lend/jupiter/vaults")

    async def get_jupiter_borrow_positions(self, wallet: str) -> Dict[str, Any]:
        if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", wallet or ""):
            raise ValueError("A valid Solana wallet address is required.")
        return await self._request(
            "GET", "/api/v1/defi/lend/jupiter/borrow-positions", params={"wallet": wallet}
        )

    async def get_aave_markets(self, chain_id: int) -> Dict[str, Any]:
        supported = {1, 10, 137, 42161, 43114, 8453}
        if chain_id not in supported:
            raise ValueError("SPARTA Aave V3 partner market data is not enabled on this EVM network.")
        return await self._request(
            "GET", "/api/v1/defi/lend/evm/aave-markets", params={"chainId": chain_id}
        )

    async def get_venus_markets(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v1/defi/lend/evm/venus-markets")

    @staticmethod
    def _validate_operation_request(request: Mapping[str, Any]) -> None:
        if not isinstance(request, Mapping) or not request:
            raise ValueError("A non-empty operation request is required.")
        forbidden = {"privatekey", "secretkey", "seed", "mnemonic", "signature"}
        def walk(value: Any) -> None:
            if isinstance(value, Mapping):
                for key, child in value.items():
                    if str(key).replace("_", "").lower() in forbidden:
                        raise ValueError("Signing secrets and signatures must never be sent to SPARTA.")
                    walk(child)
            elif isinstance(value, (list, tuple)):
                for child in value:
                    walk(child)
        walk(request)

    @staticmethod
    def _validate_unsigned_solana_transaction(result: Mapping[str, Any], label: str) -> None:
        transaction = result.get("transaction")
        if not isinstance(transaction, str) or not transaction:
            raise SpartaDefiAPIError(f"SPARTA did not return an unsigned {label} transaction.")
        try:
            decoded = base64.b64decode(transaction, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SpartaDefiAPIError(f"SPARTA returned an invalid base64 {label} transaction.") from exc
        if not decoded:
            raise SpartaDefiAPIError(f"SPARTA returned an empty {label} transaction.")
        if result.get("signing") != "user_wallet" or result.get("network") != "mainnet-beta":
            raise SpartaDefiAPIError("SPARTA returned an unexpected signing or network mode.")

    @staticmethod
    def _validate_atomic_evm_calls(result: Mapping[str, Any]) -> None:
        if result.get("atomicRequired") is not True:
            raise SpartaDefiAPIError("EVM lending response did not require atomic batch execution.")
        if result.get("signing") != "user_wallet":
            raise SpartaDefiAPIError("EVM lending response did not require local user-wallet signing.")
        calls = result.get("calls")
        if not isinstance(calls, list) or not calls:
            raise SpartaDefiAPIError("SPARTA did not return an executable EVM call list.")
        for index, call in enumerate(calls):
            if not isinstance(call, Mapping):
                raise SpartaDefiAPIError(f"EVM lending call {index} is not an object.")
            target, data, value = call.get("to"), call.get("data"), call.get("value", "0")
            if not isinstance(target, str) or not re.fullmatch(r"0x[0-9a-fA-F]{40}", target):
                raise SpartaDefiAPIError(f"EVM lending call {index} has an invalid target address.")
            if not isinstance(data, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})*", data):
                raise SpartaDefiAPIError(f"EVM lending call {index} has invalid calldata.")
            if not isinstance(value, (str, int)) or not re.fullmatch(r"(?:0x[0-9a-fA-F]+|[0-9]+)", str(value)):
                raise SpartaDefiAPIError(f"EVM lending call {index} has an invalid native value.")

    async def operate_solana_perps(self, request: Mapping[str, Any]) -> Dict[str, Any]:
        """Prepare a Jupiter Perps unsigned transaction; caller must verify and sign it."""
        self._validate_operation_request(request)
        action = str(request.get("action", ""))
        if action not in {
            "open", "close", "change_collateral", "cancel_order",
            "take_profit", "stop_loss",
        }:
            raise ValueError("Unsupported Jupiter Perps action.")
        result = await self._request(
            "POST", "/api/v1/defi/solana/jupiter/perps/operate", body=request
        )
        self._validate_unsigned_solana_transaction(result, "Solana perps")
        return result

    async def operate_solana_lending(
        self, protocol: str, request: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Prepare an unsigned Solana lending transaction; caller must verify and sign it."""
        if protocol not in self.SOLANA_LENDING:
            raise ValueError("Supported Solana lending providers: kamino, jupiter/earn, jupiter/borrow.")
        self._validate_operation_request(request)
        result = await self._request(
            "POST", f"/api/v1/defi/solana/{protocol}/operate", body=request
        )
        self._validate_unsigned_solana_transaction(result, "Solana lending")
        return result

    async def operate_evm_lending(
        self, protocol: str, request: Mapping[str, Any]
    ) -> Dict[str, Any]:
        """Prepare EVM lending calls; caller must validate and execute the full atomic batch."""
        if protocol not in self.EVM_LENDING:
            raise ValueError("Supported EVM lending providers: aave and venus.")
        self._validate_operation_request(request)
        result = await self._request(
            "POST", f"/api/v1/defi/evm/{protocol}/operate", body=request
        )
        self._validate_atomic_evm_calls(result)
        # Preserve order and require one atomic batch; sequential transactions are never a fallback.
        result["executionRequirement"] = "atomic_batch_required"
        return result

    async def close(self) -> None:
        """Close an injected session if the caller owns its lifecycle elsewhere: no-op."""
        return None
