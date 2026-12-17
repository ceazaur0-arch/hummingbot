import unittest
from typing import Any, Dict

from hummingbot.connector.sparta_defi.sparta_defi_api import (
    SpartaDefiAPI,
    SpartaDefiAPIError,
)


class FakeResponse:
    def __init__(self, payload: Dict[str, Any], status: int = 200):
        self.payload = payload
        self.status = status

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self, content_type=None):
        return self.payload


class FakeSession:
    def __init__(self, payload: Dict[str, Any], status: int = 200):
        self.payload = payload
        self.status = status
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return FakeResponse(self.payload, self.status)


class SpartaDefiAPITest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.key = "spk_" + "A" * 24

    async def test_solana_perps_market_uses_allowlisted_asset_path(self):
        session = FakeSession({"markets": []})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.get_solana_perps_market("sol")
        self.assertEqual(result, {"markets": []})
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "GET")
        self.assertEqual(
            url, "https://provider.example/api/v1/defi/perps/solana/market/SOL"
        )
        self.assertEqual(kwargs["headers"]["x-api-key"], self.key)

    async def test_solana_perps_positions_use_partner_read_route(self):
        session = FakeSession({"dataList": []})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.get_solana_perps_positions("11111111111111111111111111111111")
        self.assertEqual(result, {"dataList": []})
        self.assertTrue(session.calls[0][1].endswith(
            "/api/v1/defi/perps/solana/positions"
        ))
        self.assertEqual(
            session.calls[0][2]["params"]["walletAddress"],
            "11111111111111111111111111111111",
        )

    async def test_lending_positions_use_provider_account_routes(self):
        session = FakeSession({"positions": []})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        await api.get_kamino_positions("11111111111111111111111111111111")
        self.assertTrue(session.calls[0][1].endswith(
            "/api/v1/defi/lend/kamino/positions"
        ))
        await api.get_jupiter_borrow_positions("11111111111111111111111111111111")
        self.assertTrue(session.calls[1][1].endswith(
            "/api/v1/defi/lend/jupiter/borrow-positions"
        ))

    async def test_invented_transaction_status_route_is_not_exposed(self):
        api = SpartaDefiAPI("https://provider.example", self.key)
        self.assertFalse(hasattr(api, "transaction_status"))

    async def test_solana_perps_operation_requires_unsigned_transaction(self):
        session = FakeSession(
            {
                "transaction": "dHJhbnNhY3Rpb24=",
                "network": "mainnet-beta",
                "signing": "user_wallet",
            }
        )
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.operate_solana_perps({"action": "open"})
        self.assertEqual(result["transaction"], "dHJhbnNhY3Rpb24=")
        self.assertEqual(session.calls[0][0], "POST")
        self.assertTrue(session.calls[0][1].endswith(
            "/api/v1/defi/solana/jupiter/perps/operate"
        ))

    async def test_solana_perps_operation_rejects_unexpected_signing_mode(self):
        session = FakeSession(
            {
                "transaction": "dHJhbnNhY3Rpb24=",
                "network": "mainnet-beta",
                "signing": "server_wallet",
            }
        )
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        with self.assertRaises(SpartaDefiAPIError):
            await api.operate_solana_perps({"action": "open"})

    async def test_evm_lending_marks_atomic_execution_requirement(self):
        session = FakeSession(
            {
                "calls": [
                    {"to": "0x" + "1" * 40, "data": "0x1234", "value": "0"}
                ],
                "atomicRequired": True,
                "signing": "user_wallet",
            }
        )
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.operate_evm_lending(
            "aave",
            {
                "chainId": 8453,
                "action": "supply",
                "wallet": "0x" + "2" * 40,
                "asset": "0x" + "3" * 40,
                "amount": "1000000",
            },
        )
        self.assertEqual(result["executionRequirement"], "atomic_batch_required")
        self.assertEqual(len(result["calls"]), 1)

    async def test_evm_lending_rejects_empty_call_list(self):
        session = FakeSession({"calls": []})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        with self.assertRaises(SpartaDefiAPIError):
            await api.operate_evm_lending("venus", {"action": "supply"})

    async def test_solana_perps_operation_rejects_invalid_base64(self):
        session = FakeSession({
            "transaction": "not base64!",
            "network": "mainnet-beta",
            "signing": "user_wallet",
        })
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        with self.assertRaises(SpartaDefiAPIError):
            await api.operate_solana_perps({"action": "open"})

    async def test_operation_request_rejects_private_key_material(self):
        api = SpartaDefiAPI("https://provider.example", self.key)
        with self.assertRaises(ValueError):
            await api.operate_solana_perps({"action": "open", "private_key": "never-send-this"})

    async def test_evm_lending_rejects_non_atomic_response(self):
        session = FakeSession({
            "calls": [{"to": "0x" + "1" * 40, "data": "0x1234", "value": "0"}],
            "atomicRequired": False,
            "signing": "user_wallet",
        })
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        with self.assertRaises(SpartaDefiAPIError):
            await api.operate_evm_lending("aave", {"action": "supply"})

    async def test_evm_lending_rejects_malformed_call_target(self):
        session = FakeSession({
            "calls": [{"to": "not-an-address", "data": "0x1234", "value": "0"}],
            "atomicRequired": True,
            "signing": "user_wallet",
        })
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        with self.assertRaises(SpartaDefiAPIError):
            await api.operate_evm_lending("venus", {"action": "supply"})

    async def test_gmx_markets_use_authenticated_partner_api_route(self):
        session = FakeSession({"provider": "gmx-v2", "chainId": 42161, "markets": []})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        await api.get_evm_perps_markets(42161)
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "GET")
        self.assertTrue(url.endswith("/api/v1/defi/evm/gmx/markets"))
        self.assertEqual(kwargs["params"]["chainId"], 42161)

    async def test_gmx_prepare_order_requires_typed_data_and_wallet_match(self):
        wallet = "0x" + "1" * 40
        session = FakeSession({
            "provider": "gmx-v2", "chainId": 42161, "from": wallet,
            "requestId": "request-1", "idempotencyKey": "idem-1",
            "payloadType": "typed-data",
            "payload": {"batchParams": {"x": "1"}, "relayParams": {"y": "2"}},
            "feePayment": {
                "token": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "requiredBeforeSubmit": True,
                "calls": [
                    {"to": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "data": "0xa9059cbb" + "1" * 128, "value": "0"},
                    {"to": "0xaf88d065e77c8cC2239327C5EDb3A432268e5831", "data": "0xa9059cbb" + "2" * 128, "value": "0"},
                ],
            },
        })
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.prepare_evm_gmx_order({
            "chainId": 42161, "from": wallet, "kind": "increase",
            "direction": "long", "symbol": "BTC/USD", "sizeUsd": "1000000000000000000000000000000",
            "collateralToken": "USDC", "collateralAmount": "20000000",
        })
        self.assertEqual(result["requestId"], "request-1")
        self.assertTrue(session.calls[0][1].endswith("/api/v1/defi/evm/gmx/prepare-order"))
        self.assertEqual(session.calls[0][2]["json"]["from"], wallet)

    async def test_gmx_decrease_preparation_does_not_require_opening_fee(self):
        wallet = "0x" + "1" * 40
        session = FakeSession({
            "provider": "gmx-v2", "chainId": 42161, "from": wallet,
            "requestId": "close-request", "idempotencyKey": "close-idem",
            "payloadType": "typed-data",
            "payload": {"batchParams": {"x": "1"}, "relayParams": {"y": "2"}},
            "feePayment": None,
        })
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        result = await api.prepare_evm_gmx_order({
            "chainId": 42161, "from": wallet, "kind": "decrease",
            "direction": "long", "symbol": "BTC/USD", "sizeUsd": "1000000000000000000000000000000",
        })
        self.assertIsNone(result["feePayment"])

    async def test_gmx_prepare_order_rejects_signing_secrets(self):
        api = SpartaDefiAPI("https://provider.example", self.key)
        with self.assertRaises(ValueError):
            await api.prepare_evm_gmx_order({
                "chainId": 42161, "from": "0x" + "1" * 40,
                "kind": "increase", "direction": "long", "symbol": "BTC",
                "sizeUsd": "1000", "collateralToken": "USDC",
                "collateralAmount": "1000", "private_key": "must-not-leave",
            })

    async def test_gmx_submit_order_sends_signature_not_private_key(self):
        session = FakeSession({"provider": "gmx-v2", "requestId": "request-1", "status": "pending"})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        await api.submit_evm_gmx_order(42161, "0x" + "1" * 40, "request-1", "0x" + "a" * 130, ["0x" + "b" * 64, "0x" + "c" * 64])
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/api/v1/defi/evm/gmx/submit-order"))
        self.assertEqual(kwargs["json"]["signature"], "0x" + "a" * 130)
        self.assertEqual(len(kwargs["json"]["feeTxHashes"]), 2)
        self.assertNotIn("private_key", kwargs["json"])

    async def test_gmx_submit_rejects_missing_fee_receipts(self):
        api = SpartaDefiAPI("https://provider.example", self.key)
        with self.assertRaises(ValueError):
            await api.submit_evm_gmx_order(
                42161, "0x" + "1" * 40, "request-1", "0x" + "a" * 130, ["0x" + "b" * 64]
            )

    async def test_gmx_order_status_uses_request_id(self):
        session = FakeSession({"provider": "gmx-v2", "requestId": "request-1", "status": {"status": "executed"}})
        api = SpartaDefiAPI("https://provider.example", self.key, session=session)
        await api.get_evm_gmx_order_status(43114, "request-1")
        self.assertTrue(session.calls[0][1].endswith("/api/v1/defi/evm/gmx/order-status"))
        self.assertEqual(session.calls[0][2]["params"]["requestId"], "request-1")

    async def test_unsupported_evm_perps_chain_is_rejected(self):
        api = SpartaDefiAPI("https://provider.example", self.key)
        with self.assertRaises(ValueError):
            await api.get_evm_perps_markets(8453)


if __name__ == "__main__":
    unittest.main()
