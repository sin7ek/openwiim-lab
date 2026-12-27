import argparse
import unittest
from unittest.mock import AsyncMock, patch

from openwiim_lab.leadtime import (
    GET_LEADTIME, SET_LEADTIME, get_leadtime, normalize_leadtime, set_leadtime, private_ipv4,
)


class NormalizeTests(unittest.TestCase):
    def test_formats(self):
        for value, expected in [(600, 600), ("600", 600),
                                ({"status": "OK", "leadtime": "800"}, 800)]:
            self.assertEqual(normalize_leadtime(value), expected)

    def test_reject(self):
        for value in (None, {}, True, 600.5, -1, "unknown command",
                      {"status": "Failed", "leadtime": "800"},
                      {"status": "OK"}, {"error": "failed", "leadtime": 800}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_leadtime(value)

    def test_private_targets(self):
        self.assertEqual(private_ipv4("192.168.1.50"), "192.168.1.50")
        for value in ("example.com", "8.8.8.8", "127.0.0.1", "169.254.1.1"):
            with self.assertRaises(argparse.ArgumentTypeError):
                private_ipv4(value)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_only(self):
        client = AsyncMock()
        client.send_command.return_value = {"status": "OK", "leadtime": "800"}
        self.assertEqual(await get_leadtime(client), 800)
        client.send_command.assert_awaited_once_with(GET_LEADTIME)

    async def test_no_confirmation(self):
        client = AsyncMock()
        with self.assertRaises(ValueError):
            await set_leadtime(client, 800, expected=600)
        client.send_command.assert_not_awaited()

    async def test_invalid_values(self):
        client = AsyncMock()
        for value in (600.0, False, 0, 1000, "800"):
            with self.assertRaises(ValueError):
                await set_leadtime(client, value, expected=600, confirm=True)
        client.send_command.assert_not_awaited()

    async def test_mismatch_and_noop(self):
        client = AsyncMock()
        client.send_command.return_value = 600
        with self.assertRaises(ValueError):
            await set_leadtime(client, 600, expected=800, confirm=True)
        client.send_command.assert_awaited_once_with(GET_LEADTIME)
        client.reset_mock()
        result = await set_leadtime(client, 600, expected=600, confirm=True)
        self.assertFalse(result["write_attempted"])
        self.assertTrue(result["verified"])
        client.send_command.assert_awaited_once_with(GET_LEADTIME)

    async def test_write_and_verify(self):
        client = AsyncMock()
        client.send_command.side_effect = [600, {}, {"status": "OK", "leadtime": 800}]
        result = await set_leadtime(client, 800, expected=600, confirm=True)
        self.assertTrue(result["verified"])
        self.assertEqual([x.args[0] for x in client.send_command.await_args_list],
                         [GET_LEADTIME, SET_LEADTIME + "800", GET_LEADTIME])

    async def test_unverified_no_repeat(self):
        for middle in ({}, RuntimeError("timeout")):
            client = AsyncMock()
            client.send_command.side_effect = [600, middle, 600]
            result = await set_leadtime(client, 800, expected=600, confirm=True)
            self.assertFalse(result["verified"])
            self.assertEqual(client.send_command.await_count, 3)

    async def test_failed_initial_read_never_writes(self):
        client = AsyncMock()
        client.send_command.return_value = {}
        with self.assertRaises(ValueError):
            await set_leadtime(client, 800, expected=600, confirm=True)
        client.send_command.assert_awaited_once_with(GET_LEADTIME)

 
class CatalogTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_leadtime_formats_and_invalid(self):
        from openwiim_lab.network import command
        for raw, outcome, status in (
            ("600", "json", 200),
            ('{"status":"OK","leadtime":"800"}', "json", 200),
            ("unknown command", "rejected", 200),
            ('{"status":"OK"}', "inconclusive", 200),
            ("600", "http_error", 404),
        ):
            with self.subTest(raw=raw, status=status):
                with patch("openwiim_lab.network.get_text", new=AsyncMock(return_value=(status, raw))):
                    result = await command("192.168.1.50", "https", GET_LEADTIME)
                self.assertEqual(result["outcome"], outcome)

    async def test_other_scalar_still_inconclusive(self):
        from openwiim_lab.network import command
        with patch("openwiim_lab.network.get_text", new=AsyncMock(return_value=(200, "600"))):
            result = await command("192.168.1.50", "https", "getStatusEx")
        self.assertEqual(result["outcome"], "inconclusive")

    def test_only_read_command_in_catalog(self):
        from openwiim_lab.catalog import CATALOG
        commands = [row[0] for row in CATALOG]
        self.assertIn(GET_LEADTIME, commands)
        self.assertFalse(any(c.startswith(SET_LEADTIME) for c in commands))


if __name__ == "__main__":
    unittest.main()
