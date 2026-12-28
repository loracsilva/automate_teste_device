# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""iOS Device Driver skeleton backed by WebDriverAgent (WDA).

Transport parity with :mod:`artemis.drivers.android.adb_driver`:

* ADB              -> go-ios / pymobiledevice3 (device pairing, port forward,
                      DDI mount for iOS 17+). Neither process is started here;
                      the caller is expected to already have WDA's HTTP port
                      forwarded to ``wda_url`` (e.g. via ``ios runwda`` or
                      ``pymobiledevice3 developer dvt ...``) before ``connect``.
* UIAutomator2     -> WebDriverAgent HTTP API, driven through the ``wda``
                      (facebook-wda) client.
* scrcpy           -> WDA's own screenshot/MJPEG endpoints.
* Accessibility
  Helper APK       -> no equivalent yet; would be a separate XCUITest-based
                      companion app, out of scope for this skeleton.

Known gaps (raise ``NotImplementedError``, intentionally unimplemented):

* ``execute_shell``: iOS apps run sandboxed; there is no ADB-shell analogue
  without a jailbreak. Diagnostics should go through WDA/pymobiledevice3
  syslog APIs instead of a generic shell.
* ``start_video_recording`` / ``stop_video_recording``: WDA has no built-in
  screen recorder; a real implementation would shell out to ``ios video``
  (go-ios) or stream WDA's MJPEG endpoint to a file.
"""

import asyncio
import base64
from pathlib import Path
from typing import Any, Literal

from artemis.drivers.base import BaseDeviceDriver, KeyCode, ScreenData, SwipeDirection
from third_party.mobile_use.utils.logger import get_logger

logger = get_logger(__name__)

# WDA's pressButton endpoint only exposes a handful of hardware buttons.
# There is no "back" (iOS has no system back button) or "enter" (send as text).
IOS_BUTTON_MAP: dict[str, str] = {
    "home": "home",
    "power": "power",
    "volume_up": "volumeUp",
    "volume_down": "volumeDown",
}


def _flatten_wda_tree(node: dict[str, Any], out: list[dict[str, Any]]) -> None:
    """Flattens WDA's nested JSON accessibility tree into flat element dicts.

    Mirrors the shape ``BaseDeviceDriver.find_element`` expects from the
    Android UIAutomator2 path: ``resource_id``, ``text``, ``bounds``.
    """
    rect = node.get("rect") or {}
    x, y = rect.get("x"), rect.get("y")
    w, h = rect.get("width"), rect.get("height")
    bounds: list[int] | None = None
    if all(isinstance(v, (int, float)) for v in (x, y, w, h)):
        bounds = [int(x), int(y), int(x + w), int(y + h)]

    out.append(
        {
            "resource_id": node.get("name") or "",
            "text": node.get("label") or node.get("value") or "",
            "class": node.get("type"),
            "bounds": bounds,
            "enabled": node.get("enabled", True),
            "visible": node.get("visible", True),
        }
    )
    for child in node.get("children", []) or []:
        _flatten_wda_tree(child, out)


class IosWdaDriver(BaseDeviceDriver):
    """iOS device driver using WebDriverAgent over its HTTP API.

    Requires WDA already running on-device and its port reachable at
    ``wda_url`` (forwarded over usbmux via go-ios/pymobiledevice3, or
    directly if driving a simulator on localhost).
    """

    def __init__(
        self,
        device_id: str,
        wda_url: str = "http://127.0.0.1:8100",
        bundle_id: str | None = None,
        width: int = 390,
        height: int = 844,
    ):
        self._device_id = device_id  # UDID
        self._wda_url = wda_url
        self._bundle_id = bundle_id
        self._width = width
        self._height = height
        self._client: Any | None = None
        self._session: Any | None = None
        self._recording = False

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def screen_size(self) -> tuple[int, int]:
        return (self._width, self._height)

    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                import wda  # facebook-wda
            except ImportError as e:
                raise RuntimeError(
                    "iOS driver requires the 'wda' (facebook-wda) package: "
                    "pip install facebook-wda"
                ) from e
            self._client = wda.Client(self._wda_url)
        return self._client

    async def connect(self) -> None:
        """Verifies WDA is reachable and starts/attaches a session."""
        try:
            status = await asyncio.to_thread(lambda: self.client.status())
            logger.info(f"iOS device '{self._device_id}' WDA reachable: {status}")
            if self._bundle_id:
                self._session = await asyncio.to_thread(self.client.session, self._bundle_id)
            else:
                self._session = await asyncio.to_thread(self.client.session)
            size = await asyncio.to_thread(lambda: self.client.window_size())
            if size:
                self._width, self._height = int(size[0]), int(size[1])
        except Exception as e:
            logger.warning(f"Connecting to iOS device '{self._device_id}' via WDA: {e}")

    async def disconnect(self) -> None:
        """Closes the WDA session. Does not tear down the usbmux tunnel."""
        if self._recording:
            await self.stop_video_recording()
        if self._session is not None:
            try:
                await asyncio.to_thread(self._session.close)
            except Exception as e:
                logger.debug(f"WDA session close failed: {e}")
            self._session = None

    async def get_screen_data(self, skip_settling: bool = False) -> ScreenData:
        """Captures screenshot + accessibility tree via WDA."""
        if not skip_settling:
            await asyncio.sleep(0.3)

        screenshot_base64 = ""
        screenshot_bytes = b""
        ui_elements: list[dict[str, Any]] = []
        ui_hierarchy_xml: str | None = None

        try:
            screenshot_base64 = await asyncio.to_thread(self.client.screenshot, format="base64")
            screenshot_bytes = base64.b64decode(screenshot_base64)
        except Exception as e:
            logger.warning(f"iOS screenshot capture failed on {self._device_id}: {e}")

        try:
            tree = await asyncio.to_thread(self.client.source, format="json")
            if isinstance(tree, dict):
                _flatten_wda_tree(tree, ui_elements)
        except Exception as e:
            logger.debug(f"WDA accessibility tree extraction failed: {e}")

        if not screenshot_base64:
            screenshot_base64 = (
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
                "+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
            )
            screenshot_bytes = base64.b64decode(screenshot_base64)

        return ScreenData(
            screenshot_bytes=screenshot_bytes,
            screenshot_base64=screenshot_base64,
            ui_hierarchy_xml=ui_hierarchy_xml,
            ui_elements=ui_elements,
            width=self._width,
            height=self._height,
            platform="ios",
        )

    async def tap(
        self,
        x: int,
        y: int,
        duration_ms: int = 100,
        times: int = 1,
        delay_ms: int = 100,
    ) -> bool:
        try:
            for i in range(max(1, times)):
                await asyncio.to_thread(self.client.tap, x, y)
                if i < times - 1:
                    await asyncio.sleep(delay_ms / 1000.0)
            return True
        except Exception as e:
            logger.error(f"Tap failed at ({x},{y}): {e}")
            return False

    async def long_press(self, x: int, y: int, duration_ms: int = 1000) -> bool:
        try:
            await asyncio.to_thread(self.client.tap_hold, x, y, duration_ms / 1000.0)
            return True
        except Exception as e:
            logger.error(f"Long press failed at ({x},{y}): {e}")
            return False

    async def swipe(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration_ms: int = 800,
    ) -> bool:
        try:
            await asyncio.to_thread(
                self.client.swipe, start_x, start_y, end_x, end_y, duration_ms / 1000.0
            )
            return True
        except Exception as e:
            logger.error(f"Swipe failed ({start_x},{start_y})->({end_x},{end_y}): {e}")
            return False

    async def swipe_direction(
        self,
        direction: SwipeDirection | Literal["up", "down", "left", "right"],
        duration_ms: int = 800,
    ) -> bool:
        dir_str = direction.value if hasattr(direction, "value") else str(direction).lower()
        mid_x = self._width // 2
        mid_y = self._height // 2

        if dir_str == "up":
            return await self.swipe(
                mid_x, int(self._height * 0.7), mid_x, int(self._height * 0.3), duration_ms
            )
        elif dir_str == "down":
            return await self.swipe(
                mid_x, int(self._height * 0.3), mid_x, int(self._height * 0.7), duration_ms
            )
        elif dir_str == "left":
            return await self.swipe(
                int(self._width * 0.75), mid_y, int(self._width * 0.25), mid_y, duration_ms
            )
        elif dir_str == "right":
            return await self.swipe(
                int(self._width * 0.25), mid_y, int(self._width * 0.75), mid_y, duration_ms
            )
        return False

    async def input_text(self, text: str, clear_existing: bool = True) -> bool:
        try:
            if clear_existing and self._session is not None:
                active = await asyncio.to_thread(self._session.active_element)
                if active is not None:
                    await asyncio.to_thread(active.clear_text)
            await asyncio.to_thread(self.client.send_keys, text)
            return True
        except Exception as e:
            logger.error(f"Input text failed for '{text}': {e}")
            return False

    async def press_key(self, key: KeyCode | str | int) -> bool:
        key_name = str(key.value if hasattr(key, "value") else key).lower()
        button = IOS_BUTTON_MAP.get(key_name)
        if button is None:
            logger.warning(f"No WDA button mapping for key '{key_name}' (no iOS equivalent)")
            return False
        try:
            await asyncio.to_thread(self.client.press_button, button)
            return True
        except Exception as e:
            logger.error(f"Press key failed for '{key_name}': {e}")
            return False

    async def launch_app(self, package_name: str) -> bool:
        """``package_name`` is treated as the app's bundle ID (e.g. com.apple.Preferences)."""
        try:
            self._bundle_id = package_name
            self._session = await asyncio.to_thread(self.client.session, package_name)
            return True
        except Exception as e:
            logger.error(f"Launch app failed for '{package_name}': {e}")
            return False

    async def stop_app(self, package_name: str) -> bool:
        try:
            await asyncio.to_thread(self.client.app_terminate, package_name)
            return True
        except Exception as e:
            logger.error(f"Stop app failed for '{package_name}': {e}")
            return False

    async def get_current_package(self) -> str | None:
        try:
            info = await asyncio.to_thread(self.client.app_current)
            if isinstance(info, dict):
                return info.get("bundleId")
            return getattr(info, "bundle_id", None)
        except Exception as e:
            logger.debug(f"get_current_package failed: {e}")
            return None

    async def execute_shell(self, command: str, timeout_seconds: float = 15.0) -> str:
        raise NotImplementedError(
            "No shell access on sandboxed iOS devices. Use go-ios/pymobiledevice3 "
            "syslog or WDA diagnostics endpoints instead."
        )

    async def start_video_recording(self, output_dir: Path | None = None) -> None:
        raise NotImplementedError(
            "WDA has no built-in screen recorder. Integrate 'ios video' (go-ios) "
            "or WDA's MJPEG stream here."
        )

    async def stop_video_recording(self) -> str | None:
        raise NotImplementedError(
            "WDA has no built-in screen recorder. Integrate 'ios video' (go-ios) "
            "or WDA's MJPEG stream here."
        )
