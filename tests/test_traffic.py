"""Fewer reads, callbacks inside the home network and a notice when they stop."""

import unittest
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.helpers.network import NoURLAvailableError

import tests.test_baseline as baseline
from custom_components.gira_one.api import (
    GiraApiAuthError,
    GiraApiClient,
    GiraApiConnectionError,
    GiraApiRequestError,
)
from custom_components.gira_one.callback_url import detect_callback_urls
from custom_components.gira_one.callbacks import async_register_callbacks
from custom_components.gira_one.cover import GiraCover
from custom_components.gira_one.runtime import StateRefresh
from custom_components.gira_one.sensor import GiraTemperatureSensor
from dev.mock_gira import TOKEN
from tests import runtime


def cover(uid: str) -> dict:
    """Return a blind with two readable points and a command."""
    return {
        "uid": uid,
        "functionType": "de.gira.schema.functions.Covering",
        "channelType": "de.gira.schema.channels.BlindWithPos",
        "dataPoints": [
            {"uid": f"{uid}-pos", "canRead": True, "canEvent": True},
            {"uid": f"{uid}-move", "canRead": True, "canEvent": True},
            {"uid": f"{uid}-step", "canRead": False},
        ],
    }


def value(uid: str, state: str = "1") -> dict:
    """Return one value as Gira reports it."""
    return {"uid": uid, "value": state}


class FunctionReadTests(unittest.IsolatedAsyncioTestCase):
    """One request per function, unless the server cannot do that."""

    def setUp(self) -> None:
        """Replace only the HTTP request."""
        with patch("custom_components.gira_one.api.async_get_clientsession"):
            self.client = GiraApiClient("gira", "user", "password", Mock())
        self.client.get_value = AsyncMock()

    async def read(self, uid: str) -> tuple[list[str], list[str]]:
        """Read a function; return the UIDs requested and those delivered."""
        self.client.get_value.reset_mock()
        data = await self.client.get_function_values(cover(uid))
        return (
            [call.args[0] for call in self.client.get_value.await_args_list],
            [item["uid"] for item in data["values"]],
        )

    async def test_one_request_reads_all_points(self) -> None:
        """Only readable points are passed on."""
        self.client.get_value.side_effect = lambda uid: {
            "values": [value(f"{uid}-{point}") for point in ("pos", "move", "step")]
        }
        self.assertEqual(await self.read("a"), (["a"], ["a-pos", "a-move"]))

    async def test_incomplete_or_rejected_reads_fall_back_per_channel(self) -> None:
        """The next function of that channel does not try again."""
        for rejected in (True, False):

            def reply(uid: str, rejected: bool = rejected) -> dict:
                if "-" in uid:
                    return {"values": [value(uid)]}
                if rejected:
                    raise GiraApiRequestError("unprocessable", status_code=422)
                return {"values": [value(f"{uid}-pos")]}

            with self.subTest(rejected=rejected):
                self.client._point_read_channels.clear()
                self.client.get_value.side_effect = reply
                points = ["a-pos", "a-move"]
                self.assertEqual(await self.read("a"), (["a", *points], points))
                points = ["b-pos", "b-move"]
                self.assertEqual(await self.read("b"), (points, points))

    async def test_unreadable_point_is_reported_once(self) -> None:
        """Repeating it every five minutes would bury other messages."""
        function = {"uid": "f", "dataPoints": [{"uid": "f-a", "canRead": True}]}
        self.client.get_value.side_effect = GiraApiRequestError("no", status_code=422)
        with self.assertLogs("custom_components.gira_one.api") as logs:
            for _ in range(3):
                await self.client.get_function_values(function)
        self.assertEqual(len(logs.output), 1)

    async def test_server_errors_end_the_read(self) -> None:
        """A locked or limited server must not receive the single reads too."""
        for status in (423, 429, 502):
            with self.subTest(status=status):
                self.client.get_value.reset_mock()
                self.client.get_value.side_effect = GiraApiRequestError(
                    "no", status_code=status
                )
                with self.assertRaises(GiraApiRequestError):
                    await self.client.get_function_values(cover("a"))
                self.client.get_value.assert_awaited_once()
        self.assertFalse(self.client._point_read_channels)


class StaleReadTests(unittest.IsolatedAsyncioTestCase):
    """A read on its way must not undo an event that arrives in the meantime."""

    def setUp(self) -> None:
        """Replace only the HTTP request."""
        with patch("custom_components.gira_one.api.async_get_clientsession"):
            self.client = GiraApiClient("gira", "user", "password", Mock())

    async def read(self, during: dict[str, str], function: dict) -> dict[str, str]:
        """Read a function while the given requests see an event for a-pos."""

        async def request(_method: str, path: str) -> tuple[int, dict]:
            uid = path.rsplit("/", 1)[1]
            if uid in during:
                self.client.record_event("a-pos", during[uid])
            points = [uid] if "-" in uid else ["a-pos", "a-move"]
            return 200, {"values": [value(point, "0") for point in points]}

        with patch.object(self.client, "_request", request):
            data = await self.client.get_function_values(function)
        return {item["uid"]: item["value"] for item in data["values"]}

    async def test_event_during_a_read_wins(self) -> None:
        """Both for one request and while reading the next point of a function."""
        self.assertEqual(
            await self.read({"a": "1"}, cover("a")), {"a-pos": "1", "a-move": "0"}
        )
        self.client._point_read_channels.add(cover("a")["channelType"])
        self.assertEqual(
            await self.read({"a-move": "1"}, cover("a")),
            {"a-pos": "1", "a-move": "0"},
        )

    async def test_earlier_events_do_not_hide_new_values(self) -> None:
        """Reconciliation still corrects a value whose event was lost."""
        self.client.record_event("a-pos", "1")
        self.assertEqual((await self.read({}, cover("a")))["a-pos"], "0")


class RetryTests(unittest.IsolatedAsyncioTestCase):
    """Failed initial reads are repeated without waiting for the next interval."""

    def setUp(self) -> None:
        """Observe the timer."""
        self.hass = Mock()
        self.client = Mock(available=True)
        self.refresh = StateRefresh(self.hass, "entry", self.client, [])
        self.refresh.request = Mock()
        self.later = self.hass.loop.call_later

    async def test_failed_initial_reads_share_one_retry(self) -> None:
        """Every entity type asks for it, but only one pass follows."""
        self.client.get_function_values = self.client.get_value = AsyncMock(
            side_effect=GiraApiRequestError("limited", status_code=429)
        )
        entry = Mock(entry_id="entry", runtime_data=runtime(refresh=self.refresh))
        temperature = GiraTemperatureSensor(
            entry,
            self.client,
            cover("b"),
            "hub",
            None,
            point={"uid": "b-pos", "name": "Current"},
            kind="key",
        )
        function = cover("a")
        for point in function["dataPoints"]:
            point["name"] = point["uid"]
        for entity in (
            GiraCover(entry, self.client, function, "hub"),
            temperature,
        ):
            entity.hass = self.hass
            await entity._fetch_initial_state()
        self.later.assert_called_once_with(10, self.refresh._retry)
        self.refresh._retry()
        self.refresh.request.assert_called_once()

    async def test_no_retry_during_an_outage_or_after_unload(self) -> None:
        """The monitor reconciles after an outage; unload cancels the timer."""
        self.refresh.retry()
        self.client.available = False
        self.refresh._retry()
        self.refresh.retry()
        await self.refresh.stop()
        self.later.return_value.cancel.assert_called_once()
        self.refresh.retry()
        self.assertEqual(self.later.call_count, 2)
        self.refresh.request.assert_not_called()


class TokenTests(unittest.IsolatedAsyncioTestCase):
    """The token stays out of the address where the API allows it."""

    asyncSetUp = baseline.GiraBaselineTests.asyncSetUp

    async def test_token_location(self) -> None:
        """v3 takes the header, v2 keeps the query parameter."""
        for version in ("v3", "v2"):
            with self.subTest(version=version):
                self.simulator.version = version
                self.client._api_version = "v3"
                await self.client.check_api_availability()
                await self.client.register_client("urn:homeassistant:test")
                with patch.object(
                    self.client._session, "request", wraps=self.client._session.request
                ) as request:
                    await self.client.get_ui_config()
                sent = request.call_args.kwargs
                header = sent["headers"].get("Authorization")
                self.assertEqual(header, f"Bearer {TOKEN}" if version == "v3" else None)
                self.assertEqual("token" in sent["params"], version == "v2")


class CallbackAddressTests(unittest.IsolatedAsyncioTestCase):
    """Prefer the home network without breaking external-only setups."""

    async def register(self, *replies: object) -> tuple[bool, list[str]]:
        """Register with an internal and an external address available."""
        api = Mock(register_callbacks=AsyncMock(side_effect=replies))
        with patch(
            "custom_components.gira_one.callbacks.detect_callback_urls",
            return_value=["https://home", "https://away"],
        ):
            result = await async_register_callbacks(
                Mock(data={}), Mock(entry_id="entry", data={}), api
            )
        urls = [call.args[0] for call in api.register_callbacks.await_args_list]
        return result, [url.split("/api/")[0] for url in urls]

    def test_order_and_duplicates(self) -> None:
        """The address inside the home network comes first."""
        for internal, external, expected in (
            ("https://home", "https://away", ["https://home", "https://away"]),
            ("https://away", "https://away", ["https://away"]),
            (None, None, []),
        ):

            def get_url(
                _hass: object,
                *,
                prefer_external: bool,
                urls: tuple = (internal, external),
                **_: object,
            ) -> str:
                if url := urls[prefer_external]:
                    return url
                raise NoURLAvailableError

            with (
                self.subTest(expected=expected),
                patch("custom_components.gira_one.callback_url.get_url", get_url),
            ):
                self.assertEqual(detect_callback_urls(Mock()), expected)

    async def test_external_address_is_the_fallback(self) -> None:
        """An address that fails or takes too long leads to the next one."""
        both = ["https://home", "https://away"]
        self.assertEqual(await self.register(True), (True, ["https://home"]))
        for failure in (
            GiraApiRequestError("callbackTestFailed", status_code=400),
            GiraApiConnectionError("timeout"),
        ):
            with self.subTest(failure=failure):
                self.assertEqual(await self.register(failure, True), (True, both))
                self.assertEqual(await self.register(failure, failure), (False, both))
        self.assertEqual(
            await self.register(GiraApiAuthError("expired")), (False, ["https://home"])
        )


class MissingEventTests(unittest.IsolatedAsyncioTestCase):
    """Only repeated changes in complete silence lead to a notice."""

    def setUp(self) -> None:
        """Observe the issue registry."""
        self.refresh = StateRefresh(Mock(), "entry", Mock(), [])
        patcher = patch("custom_components.gira_one.runtime.ir")
        self.registry = patcher.start()
        self.addCleanup(patcher.stop)

    def passes(self, *states: str) -> None:
        """Reconcile once for each state."""
        for state in states:
            self.refresh._check_delivery({"a": state})

    async def test_notice_after_three_missed_changes(self) -> None:
        """A quiet house is fine; the notice goes away with the next event."""
        self.passes("0", "0", "1", "1", "0")
        self.registry.async_create_issue.assert_not_called()
        self.passes("1", "0")
        self.registry.async_create_issue.assert_called_once()
        self.registry.async_delete_issue.assert_not_called()
        self.refresh.delivered = True
        self.passes("0")
        self.registry.async_delete_issue.assert_called_once()
        self.passes("1", "0", "1")
        self.assertEqual(self.registry.async_create_issue.call_count, 2)

    async def test_any_event_resets_the_count(self) -> None:
        """A single lost event is not a pattern."""
        for _ in range(3):
            self.passes("0", "1", "0")
            self.refresh.delivered = True
        self.registry.async_create_issue.assert_not_called()

    async def test_unload_removes_the_notice(self) -> None:
        """A disabled entry leaves nothing behind."""
        self.passes("0", "1", "0", "1")
        await self.refresh.stop()
        self.registry.async_delete_issue.assert_called_once()

    async def test_reads_feed_the_check(self) -> None:
        """Reconciliation passes on the points that should send events."""
        function = cover("a")
        function["dataPoints"][1]["canEvent"] = False
        self.refresh.functions = [function]
        self.refresh.client.get_function_values = AsyncMock(
            return_value={"values": [value("a-pos"), value("a-move")]}
        )
        self.refresh.pending = True
        with patch("custom_components.gira_one.runtime.async_dispatcher_send") as send:
            await self.refresh._run()
        self.assertEqual(self.refresh.values, {"a-pos": "1"})
        self.assertEqual(send.call_count, 2)


if __name__ == "__main__":
    unittest.main()
