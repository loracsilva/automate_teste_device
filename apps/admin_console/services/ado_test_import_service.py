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

"""Parses Azure DevOps Test Plan "Export to Excel" spreadsheets into Artemis tasks.

ADO's Test Plans > Test Cases > "Export to Excel" produces one row per test
step, with the Test Case ID/Title/Area Path/Priority repeated (or blank, on
merged-cell exports) across every step row of the same case. This module
groups those rows back into test cases and turns each one into a Pro-profile
Artemis goal + expected-output pair.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import re

from openpyxl import load_workbook

# ADO Test Plan exports name each test case "US <number> [...] CT<nn> [...] -
# <description>", with the User Story prefix repeated verbatim across every
# case that belongs to it. There is no separate User Story column in the
# export, so the US grouping key/title are recovered from that shared prefix.
_US_CASE_SPLIT_RE = re.compile(r"\s*(?=CT\d+)", re.IGNORECASE)
_US_NUMBER_RE = re.compile(r"US\s*(\d+)", re.IGNORECASE)

# Column header aliases ADO's exporter (and hand-edited copies of it) uses,
# matched case-insensitively with whitespace collapsed.
_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "id": ("id", "test case id", "workitemid"),
    "title": ("title", "test case title"),
    "step_no": ("test step", "step", "step no", "step #", "step number"),
    "action": ("step action", "action", "test step action"),
    "expected": (
        "step expected result",
        "expected result",
        "test step expected result",
        "step expected",
    ),
    "area_path": ("area path",),
    "priority": ("priority",),
}


@dataclass
class AdoTestStep:
    step_no: int
    action: str
    expected_result: str


@dataclass
class AdoTestCase:
    id: str
    title: str
    us_key: str
    us_title: str
    case_title: str
    area_path: str | None = None
    priority: str | None = None
    steps: list[AdoTestStep] = field(default_factory=list)

    @property
    def goal(self) -> str:
        header = (
            self.title if self.id == self.title else f"Caso de teste ADO #{self.id}: {self.title}"
        )
        lines = [header, "", "Execute estes passos no aplicativo, em ordem:"]
        for step in self.steps:
            lines.append(f"{step.step_no}. {step.action}")
        return "\n".join(lines)

    @property
    def expected_output(self) -> str:
        lines = [
            f"Passo {step.step_no}: {step.expected_result}"
            for step in self.steps
            if step.expected_result
        ]
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "us_key": self.us_key,
            "us_title": self.us_title,
            "case_title": self.case_title,
            "area_path": self.area_path,
            "priority": self.priority,
            "step_count": len(self.steps),
            "steps": [
                {"step_no": s.step_no, "action": s.action, "expected_result": s.expected_result}
                for s in self.steps
            ],
            "goal": self.goal,
            "expected_output": self.expected_output,
        }


def _split_us_and_case_title(title: str) -> tuple[str, str, str]:
    """Split a case title into (us_key, us_title, case_title).

    "US 526066 [HUB] [INTERPLAYERS] CT01 [CA03] - Informar timeout" becomes
    us_key="526066", us_title="US 526066 [HUB] [INTERPLAYERS]",
    case_title="CT01 [CA03] - Informar timeout". Titles that don't follow the
    "US ... CT<nn> ..." convention become their own single-case group.
    """
    parts = _US_CASE_SPLIT_RE.split(title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip():
        us_title, case_title = parts[0].strip(), parts[1].strip()
        number_match = _US_NUMBER_RE.search(us_title)
        us_key = number_match.group(1) if number_match else us_title
        return us_key, us_title, case_title
    return title, title, title


def group_cases_by_user_story(cases: list[AdoTestCase]) -> list[dict]:
    """Group parsed cases into their User Story buckets, preserving order."""
    groups: dict[str, dict] = {}
    order: list[str] = []
    for case in cases:
        if case.us_key not in groups:
            groups[case.us_key] = {"us_key": case.us_key, "us_title": case.us_title, "cases": []}
            order.append(case.us_key)
        groups[case.us_key]["cases"].append(case.to_dict())
    return [groups[key] for key in order]


def _normalize_header(value: object) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _match_columns(header_row: list[object]) -> dict[str, int]:
    normalized = [_normalize_header(h) for h in header_row]
    resolved: dict[str, int] = {}
    for field_name, aliases in _COLUMN_ALIASES.items():
        for idx, header in enumerate(normalized):
            if header in aliases:
                resolved[field_name] = idx
                break
    missing = [f for f in ("title", "action") if f not in resolved]
    if missing:
        raise ValueError(
            "Planilha não reconhecida como export de Test Plan do ADO. "
            f"Colunas obrigatórias não encontradas: {', '.join(missing)}. "
            "Esperado: Title/Test Case Title e Step Action/Action."
        )
    return resolved


def parse_ado_test_plan_xlsx(file_bytes: bytes) -> list[AdoTestCase]:
    """Parse an ADO Test Plan "Export to Excel" workbook into grouped test cases."""
    workbook = load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    sheet = workbook.active
    rows = list(sheet.iter_rows(values_only=True))
    workbook.close()
    if not rows:
        return []

    header = list(rows[0])
    columns = _match_columns(header)

    cases: dict[str, AdoTestCase] = {}
    order: list[str] = []
    last_id: str | None = None
    last_title: str | None = None
    last_area_path: str | None = None
    last_priority: str | None = None

    for raw_row in rows[1:]:
        if raw_row is None or all(v is None or str(v).strip() == "" for v in raw_row):
            continue

        def cell(field_name: str) -> str | None:
            idx = columns.get(field_name)
            if idx is None or idx >= len(raw_row):
                return None
            value = raw_row[idx]
            return str(value).strip() if value is not None else None

        row_title = cell("title")
        if row_title:
            # A populated Title cell marks the start of a new case. Some ADO
            # exports omit the ID column entirely (title-only export); fall
            # back to the title itself as the grouping key in that case.
            last_title = row_title
            last_id = cell("id") or row_title
            last_area_path = cell("area_path")
            last_priority = cell("priority")

        action = cell("action")
        if not last_id or not last_title or not action:
            # No case context established yet, or this is the case's own
            # header row (title/metadata only, no step to record).
            continue

        case = cases.get(last_id)
        if case is None:
            us_key, us_title, case_title = _split_us_and_case_title(last_title)
            case = AdoTestCase(
                id=last_id,
                title=last_title,
                us_key=us_key,
                us_title=us_title,
                case_title=case_title,
                area_path=last_area_path,
                priority=last_priority,
            )
            cases[last_id] = case
            order.append(last_id)

        step_no_raw = cell("step_no")
        try:
            step_no = int(float(step_no_raw)) if step_no_raw else len(case.steps) + 1
        except ValueError:
            step_no = len(case.steps) + 1

        case.steps.append(
            AdoTestStep(step_no=step_no, action=action, expected_result=cell("expected") or "")
        )

    return [cases[cid] for cid in order]
