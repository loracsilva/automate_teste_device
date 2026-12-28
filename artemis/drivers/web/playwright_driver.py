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

"""Web Device Driver skeleton backed by Playwright (playwright-python, async API).

Transport parity with :mod:`artemis.drivers.android.adb_driver` and
:mod:`artemis.drivers.ios.wda_driver`, mapped onto the page paradigm:

* ADB / WDA HTTP    -> Playwright's own browser automation protocol (CDP for
                      Chromium), driven in-process via playwright-python.
                      No forwarded port, no on-device helper: ``pip install
                      playwright && playwright install chromium`` is enough.
* UIAutomator2 /
  WDA accessibility  -> a JS ``evaluate`` snapshot of visible, interactive
                      DOM elements (tag/id/aria-label/text + bounding rect),
                      flattened into the same resource_id/text/bounds shape
                      `BaseDeviceDriver.find_element` already expects.
* scrcpy / WDA
  screenshot         -> ``page.screenshot()``.
* tap/swipe          -> ``page.mouse`` click/move/down/up. "swipe_direction"
                      maps to ``page.mouse.wheel`` (scrolling), which is the
                      web-native gesture; a literal drag is still available
                      via ``swipe``.
* launch_app /
  stop_app           -> ``package_name`` is treated as a URL: ``page.goto()``
                      / closing the page. There is no installed-app registry
                      on the web, so this is the closest equivalent.
* Accessibility
  Helper APK         -> not needed; the DOM snapshot above is always available
                      with zero setup, unlike the Android/iOS on-device agents.

Known gaps (raise ``NotImplementedError``, intentionally unimplemented):

* ``execute_shell``: there is no OS shell on a web page. ``page.evaluate``
  (arbitrary in-page JS) is the nearest equivalent and is what a real
  implementation should expose here, under a name that does not imply a
  system shell.
* ``start_video_recording`` / ``stop_video_recording``: Playwright only
  records video for a browser context's full lifetime (set via
  ``record_video_dir`` at context-creation time), not start/stop on demand.
  A real implementation has to recreate the context (losing in-page state)
  to turn recording on or off mid-session; flagged here rather than faked.
"""

import asyncio
from pathlib import Path
from typing import Any, Literal

from artemis.drivers.base import BaseDeviceDriver, KeyCode, ScreenData, SwipeDirection
from third_party.mobile_use.utils.logger import get_logger

logger = get_logger(__name__)

# Web has no hardware buttons; map what has an obvious browser equivalent.
# "back"/"enter" are handled specially in press_key (history nav / Enter key).
WEB_KEY_MAP: dict[str, str] = {
    "enter": "Enter",
    "delete": "Backspace",
}

# JS evaluated in-page to flatten visible, interactive elements into the same
# shape BaseDeviceDriver.find_element expects from the Android/iOS paths.
_SNAPSHOT_JS = """
() => {
  const out = [];
  const nodes = document.querySelectorAll(
    'a, button, input, textarea, select, [role], [onclick], [tabindex]'
  );
  for (const el of nodes) {
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const style = window.getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const l = Math.round(rect.left), t = Math.round(rect.top);
    const r = Math.round(rect.right), b = Math.round(rect.bottom);
    out.push({
      resource_id: el.id || el.getAttribute('name') || '',
      text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim(),
      class: el.tagName.toLowerCase(),
      // Android's bounds string convention ("[l,t][r,b]"), expected by the
      // shared OCR/XML fusion and formatting utilities every platform feeds
      // observations through.
      bounds: `[${l},${t}][${r},${b}]`,
      enabled: !el.disabled,
      visible: true,
    });
  }
  return out;
}
"""


class WebPlaywrightDriver(BaseDeviceDriver):
    """Web driver using Playwright's async API, no fixed target URL.

    ``device_id`` is a free-form label (e.g. "web-chromium"); the actual
    target is whatever URL ``launch_app`` is given.
    """

    def __init__(
        self,
        device_id: str = "web-chromium",
        browser_name: Literal["chromium", "firefox", "webkit"] = "chromium",
        headless: bool = True,
        width: int = 1280,
        height: int = 800,
        record_video_dir: Path | None = None,
    ):
        self._device_id = device_id
        self._browser_name = browser_name
        self._headless = headless
        self._width = width
        self._height = height
        self._record_video_dir = record_video_dir
        self._playwright: Any | None = None
        self._browser: Any | None = None
        self._context: Any | None = None
        self._page: Any | None = None

    @property
    def device_id(self) -> str:
        return self._device_id

    @property
    def screen_size(self) -> tuple[int, int]:
        return (self._width, self._height)

    async def connect(self) -> None:
        """Launches the browser and opens a blank page."""
        try:
            from playwright.async_api import async_playwright
        except ImportError as e:
            raise RuntimeError(
                "Web driver requires playwright: pip install playwright "
                "&& playwright install chromium"
            ) from e

        self._playwright = await async_playwright().start()
        browser_type = getattr(self._playwright, self._browser_name)
        self._browser = await browser_type.launch(headless=self._headless)
        context_kwargs: dict[str, Any] = {
            "viewport": {"width": self._width, "height": self._height},
        }
        if self._record_video_dir is not None:
            context_kwargs["record_video_dir"] = str(self._record_video_dir)
        self._context = await self._browser.new_context(**context_kwargs)
        self._page = await self._context.new_page()
        logger.info(f"Web driver '{self._device_id}' launched ({self._browser_name})")

        # When device_id is itself the starting URL (the common case: the UI
        # collects one URL per web task and passes it straight through as
        # device_serial), navigate there immediately instead of leaving the
        # agent to rediscover that launch_app's package_name is a URL.
        if self._device_id.startswith(("http://", "https://")):
            try:
                await self._page.goto(self._device_id)
            except Exception as e:
                logger.error(f"Initial navigation to '{self._device_id}' failed: {e}")

    async def disconnect(self) -> None:
        if self._context is not None:
            await self._context.close()
            self._context = None
            self._page = None
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None

    @property
    def page(self) -> Any:
        if self._page is None:
            raise RuntimeError("Web driver not connected; call connect() first.")
        return self._page

    async def get_screen_data(self, skip_settling: bool = False) -> ScreenData:
        if not skip_settling:
            await asyncio.sleep(0.3)

        screenshot_bytes = await self.page.screenshot(type="png")
        import base64

        screenshot_base64 = base64.b64encode(screenshot_bytes).decode("utf-8")

        ui_elements: list[dict[str, Any]] = []
        try:
            ui_elements = await self.page.evaluate(_SNAPSHOT_JS)
        except Exception as e:
            logger.debug(f"DOM snapshot extraction failed: {e}")

        return ScreenData(
            screenshot_bytes=screenshot_bytes,
            screenshot_base64=screenshot_base64,
            ui_hierarchy_xml=None,
            ui_elements=ui_elements,
            width=self._width,
            height=self._height,
            platform="web",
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
                await self.page.mouse.click(x, y)
                if i < times - 1:
                    await asyncio.sleep(delay_ms / 1000.0)
            return True
        except Exception as e:
            logger.error(f"Click failed at ({x},{y}): {e}")
            return False

    async def long_press(self, x: int, y: int, duration_ms: int = 1000) -> bool:
        try:
            await self.page.mouse.move(x, y)
            await self.page.mouse.down()
            await asyncio.sleep(duration_ms / 1000.0)
            await self.page.mouse.up()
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
            await self.page.mouse.move(start_x, start_y)
            await self.page.mouse.down()
            steps = max(1, duration_ms // 16)
            await self.page.mouse.move(end_x, end_y, steps=steps)
            await self.page.mouse.up()
            return True
        except Exception as e:
            logger.error(f"Swipe failed ({start_x},{start_y})->({end_x},{end_y}): {e}")
            return False

    async def swipe_direction(
        self,
        direction: SwipeDirection | Literal["up", "down", "left", "right"],
        duration_ms: int = 800,
    ) -> bool:
        """Mapped to page scrolling (the web-native gesture), not a drag."""
        dir_str = direction.value if hasattr(direction, "value") else str(direction).lower()
        delta = int(self._height * 0.6)
        try:
            if dir_str == "up":
                await self.page.mouse.wheel(0, -delta)
            elif dir_str == "down":
                await self.page.mouse.wheel(0, delta)
            elif dir_str == "left":
                await self.page.mouse.wheel(-delta, 0)
            elif dir_str == "right":
                await self.page.mouse.wheel(delta, 0)
            else:
                return False
            return True
        except Exception as e:
            logger.error(f"Scroll failed for direction '{dir_str}': {e}")
            return False

    async def input_text(self, text: str, clear_existing: bool = True) -> bool:
        try:
            if clear_existing:
                await self.page.keyboard.press("Control+A")
                await self.page.keyboard.press("Backspace")
            await self.page.keyboard.type(text)
            return True
        except Exception as e:
            logger.error(f"Input text failed for '{text}': {e}")
            return False

    async def press_key(self, key: KeyCode | str | int) -> bool:
        key_name = str(key.value if hasattr(key, "value") else key).lower()
        if key_name == "back":
            try:
                await self.page.go_back()
                return True
            except Exception as e:
                logger.error(f"Browser back navigation failed: {e}")
                return False
        pw_key = WEB_KEY_MAP.get(key_name)
        if pw_key is None:
            logger.warning(f"No web equivalent for key '{key_name}'")
            return False
        try:
            await self.page.keyboard.press(pw_key)
            return True
        except Exception as e:
            logger.error(f"Press key failed for '{key_name}': {e}")
            return False

    async def launch_app(self, package_name: str) -> bool:
        """``package_name`` is treated as the target URL."""
        try:
            await self.page.goto(package_name)
            return True
        except Exception as e:
            logger.error(f"Navigation failed for '{package_name}': {e}")
            return False

    async def stop_app(self, package_name: str) -> bool:
        try:
            await self.page.goto("about:blank")
            return True
        except Exception as e:
            logger.error(f"Stop app (navigate to blank) failed: {e}")
            return False

    async def get_current_package(self) -> str | None:
        try:
            return self.page.url
        except Exception as e:
            logger.debug(f"get_current_package failed: {e}")
            return None

    async def execute_shell(self, command: str, timeout_seconds: float = 15.0) -> str:
        raise NotImplementedError(
            "No OS shell on a web page. Use page.evaluate() for in-page JS "
            "execution instead of a generic shell."
        )

    async def start_video_recording(self, output_dir: Path | None = None) -> None:
        raise NotImplementedError(
            "Playwright records video for a context's whole lifetime via "
            "record_video_dir at context-creation time, not on demand. "
            "Pass record_video_dir to the constructor instead."
        )

    async def stop_video_recording(self) -> str | None:
        raise NotImplementedError(
            "Playwright records video for a context's whole lifetime via "
            "record_video_dir at context-creation time, not on demand. "
            "Close the context/driver to flush the recording to disk."
        )
