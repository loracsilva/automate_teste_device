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

"""Device Driver Factory & Registry."""

import os
from typing import TYPE_CHECKING

from adbutils import AdbClient

from artemis.config import settings
from artemis.drivers.android.adb_driver import AndroidAdbDriver
from artemis.drivers.base import BaseDeviceDriver
from artemis.drivers.ios.wda_driver import IosWdaDriver
from artemis.drivers.mock.mock_driver import MockDeviceDriver
from artemis.drivers.web.playwright_driver import WebPlaywrightDriver
from third_party.mobile_use.utils.logger import get_logger

if TYPE_CHECKING:
    from artemis.context import ArtemisContext

logger = get_logger(__name__)


def create_driver(ctx: "ArtemisContext") -> BaseDeviceDriver:
    """Instantiates the appropriate BaseDeviceDriver based on the runtime context."""
    # 1. Cloud mode check. Cloud devices are reached through the gateway's
    # RemoteUIAutomatorClient; ARTEMIS_HIERARCHY_BACKEND does not apply there
    # because the Accessibility Helper needs a local adb forward.
    if os.environ.get("ARTEMIS_CLOUD_MODE") == "1":
        if ctx.adb_client is None:
            from cloud_service.virtualization import RemoteAdbClient

            ctx.adb_client = RemoteAdbClient()
        if ctx.ui_adb_client is None:
            from cloud_service.virtualization import RemoteUIAutomatorClient

            ctx.ui_adb_client = RemoteUIAutomatorClient(adb_client=ctx.adb_client)

    # 2. Mock mode check
    if (
        getattr(ctx.device, "mobile_platform", None) == "mock"
        or os.environ.get("ARTEMIS_MOCK_DRIVER") == "1"
    ):
        return MockDeviceDriver(
            device_id=ctx.device.device_id if ctx.device else "mock-device",
            width=ctx.device.device_width if ctx.device else 1080,
            height=ctx.device.device_height if ctx.device else 2400,
        )

    # 3. iOS check. `ctx.device.mobile_platform` is the primary signal (set by
    # `artemis run --platform ios`); ARTEMIS_IOS_MODE stays as a back-compat
    # escape hatch for SDK callers that build their own ArtemisContext.
    # WDA's HTTP port must already be forwarded locally (go-ios `runwda` or
    # pymobiledevice3) before this driver can connect.
    if (
        getattr(ctx.device, "mobile_platform", None) == "ios"
        or os.environ.get("ARTEMIS_IOS_MODE") == "1"
    ):
        return IosWdaDriver(
            device_id=ctx.device.device_id if ctx.device else "ios-device",
            wda_url=settings.WDA_URL,
            bundle_id=settings.WDA_BUNDLE_ID,
            width=ctx.device.device_width if ctx.device else 390,
            height=ctx.device.device_height if ctx.device else 844,
        )

    # 4. Web check. No port forward, no on-device agent: Playwright drives a
    # local/headless browser directly. Same primary/back-compat signal pair
    # as the iOS check above.
    if (
        getattr(ctx.device, "mobile_platform", None) == "web"
        or os.environ.get("ARTEMIS_WEB_MODE") == "1"
    ):
        return WebPlaywrightDriver(
            device_id=ctx.device.device_id if ctx.device else "web-chromium",
            browser_name=settings.WEB_BROWSER,  # type: ignore[arg-type]
            headless=settings.WEB_HEADLESS,
            width=ctx.device.device_width if ctx.device else 1280,
            height=ctx.device.device_height if ctx.device else 800,
        )

    # 5. Default Android ADB driver
    if ctx.adb_client is None:
        ctx.adb_client = AdbClient(
            host=settings.ADB_HOST or "localhost", port=settings.ADB_PORT or 5037
        )

    return AndroidAdbDriver(
        device_id=ctx.device.device_id,
        adb_client=ctx.adb_client,
        ui_adb_client=getattr(ctx, "ui_adb_client", None),
        width=ctx.device.device_width,
        height=ctx.device.device_height,
    )


def get_driver(ctx: "ArtemisContext") -> BaseDeviceDriver:
    """Cached accessor for device driver in the current context."""
    if not hasattr(ctx, "_active_driver") or getattr(ctx, "_active_driver") is None:
        driver = create_driver(ctx)
        setattr(ctx, "_active_driver", driver)
    return getattr(ctx, "_active_driver")
