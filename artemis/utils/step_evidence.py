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

"""Burns a short evidence caption onto a step's screenshot.

Produces a distinct derived image (never overwrites the original, which is
content-addressed and deduplicated) with a caption bar describing what the
step did and whether it succeeded, for Test Plan / results reporting.
"""

from __future__ import annotations

import io
import textwrap

from PIL import Image, ImageDraw, ImageFont

_BAR_BG = (15, 23, 42, 235)  # slate-900, near-opaque
_PASS_COLOR = (16, 185, 129)  # emerald-500
_FAIL_COLOR = (239, 68, 68)  # red-500
_TEXT_COLOR = (255, 255, 255)
_SUBTEXT_COLOR = (203, 213, 225)  # slate-300
_PADDING = 14
_WRAP_WIDTH = 72


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def render_step_evidence_image(
    screenshot_bytes: bytes,
    step_number: int | None,
    action_description: str,
    result_text: str,
    success: bool,
) -> bytes:
    """Return JPEG bytes of ``screenshot_bytes`` with a caption bar appended.

    The bar sits below the screenshot (image is extended, not cropped) and
    reads: step number + what was done, then a pass/fail line with the result.
    """
    base = Image.open(io.BytesIO(screenshot_bytes)).convert("RGB")
    width, _ = base.size

    title_font = _load_font(max(14, width // 48))
    body_font = _load_font(max(12, width // 56))

    heading = f"Passo {step_number}" if step_number is not None else "Passo"
    action_lines = textwrap.wrap(action_description or "Ação sem descrição", width=_WRAP_WIDTH) or [
        ""
    ]
    result_lines = textwrap.wrap(result_text or "", width=_WRAP_WIDTH)

    line_height = title_font.size + 6
    body_line_height = body_font.size + 4
    bar_height = (
        _PADDING * 2
        + line_height
        + len(action_lines) * body_line_height
        + body_line_height  # spacing before result
        + len(result_lines) * body_line_height
    )

    canvas = Image.new("RGB", (width, base.height + bar_height), (15, 23, 42))
    canvas.paste(base, (0, 0))

    draw = ImageDraw.Draw(canvas, "RGBA")
    draw.rectangle([0, base.height, width, base.height + bar_height], fill=_BAR_BG)

    y = base.height + _PADDING
    status_color = _PASS_COLOR if success else _FAIL_COLOR
    draw.ellipse([_PADDING, y + 4, _PADDING + 12, y + 16], fill=status_color)
    draw.text((_PADDING + 20, y), heading, font=title_font, fill=_TEXT_COLOR)
    y += line_height

    for line in action_lines:
        draw.text((_PADDING, y), line, font=body_font, fill=_SUBTEXT_COLOR)
        y += body_line_height

    y += body_line_height - body_line_height // 2
    status_label = "Resultado: OK" if success else "Resultado: Falhou"
    draw.text((_PADDING, y), status_label, font=body_font, fill=status_color)
    y += body_line_height
    for line in result_lines:
        draw.text((_PADDING, y), line, font=body_font, fill=_SUBTEXT_COLOR)
        y += body_line_height

    out = io.BytesIO()
    canvas.save(out, format="JPEG", quality=85)
    return out.getvalue()
