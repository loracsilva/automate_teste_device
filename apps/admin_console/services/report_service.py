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

"""Self-contained HTML test report: one downloadable file with the summary,
per-test steps, screenshots (embedded as data URIs so the file is portable),
durations and errors -- no server round-trip needed to view it later.
"""

import base64
import datetime
import json
import time
from typing import Any

from jinja2 import Environment

from artemis.config import IMAGES_DIR

try:
    from admin_console.database.repositories.session_repository import session_repo
    from admin_console.database.repositories.step_repository import step_repo
    from admin_console.services.media_service import media_service
except ImportError:
    from apps.admin_console.database.repositories.session_repository import session_repo
    from apps.admin_console.database.repositories.step_repository import step_repo
    from apps.admin_console.services.media_service import media_service


_ACTION_LABELS = {
    "report_task_status": "Resultado final",
    "tap": "Toque na tela",
    "type_text": "Digitação de texto",
    "swipe": "Deslizar",
    "open_app": "Abrir app",
    "launch_app": "Abrir app",
    "ask_explorer": "Busca de elemento",
    "wait": "Aguardar",
    "key_event": "Tecla do sistema",
    "long_press": "Toque longo",
    "scroll": "Rolagem",
    "take_screenshot": "Captura de tela",
}

_ARGS_PREVIEW_LIMIT = 8
_ARGS_VALUE_TRUNCATE = 220


def _action_label(name: str) -> str:
    if not name:
        return "Ação"
    return _ACTION_LABELS.get(name, name.replace("_", " ").strip().capitalize())


def _normalize_status(status: str | None) -> str:
    s = (status or "").lower()
    if s in ("completed", "done", "pass", "success"):
        return "completed"
    if s in ("failed", "error"):
        return "failed"
    if s in ("cancelled", "canceled", "stopped"):
        return "cancelled"
    if s in ("running", "pending", "paused"):
        return "running"
    return "failed"


def _status_label(status: str) -> str:
    return {
        "completed": "Aprovado",
        "failed": "Falhou",
        "cancelled": "Cancelado",
        "running": "Em execução",
    }.get(status, status or "—")


def _fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    seconds = max(0, seconds)
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def _fmt_datetime(epoch: float | None) -> str:
    if not epoch:
        return "—"
    return datetime.datetime.fromtimestamp(epoch).strftime("%d/%m/%Y %H:%M:%S")


def _load_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return None
    return value


def _image_data_uri(image_name: str | None) -> str | None:
    if not image_name:
        return None
    name = image_name if str(image_name).endswith(".jpg") else f"{image_name}.jpg"
    try:
        images_root = IMAGES_DIR.resolve()
        path = (images_root / name).resolve(strict=True)
        if not path.is_file() or not path.is_relative_to(images_root):
            return None
        data = path.read_bytes()
        return f"data:image/jpeg;base64,{base64.b64encode(data).decode('ascii')}"
    except (OSError, ValueError):
        return None


def _step_action_object(action_taken: Any) -> dict[str, Any]:
    if isinstance(action_taken, list):
        return action_taken[0] if action_taken and isinstance(action_taken[0], dict) else {}
    if isinstance(action_taken, dict):
        return action_taken
    return {}


def _step_is_failed(step: dict[str, Any], action: dict[str, Any]) -> bool:
    if action.get("status") in ("failed", "error") or action.get("success") is False:
        return True
    if step.get("status") in ("failed", "error"):
        return True
    result = _load_json(step.get("last_execution_result"))
    if isinstance(result, dict):
        if (
            result.get("status") in ("failed", "error")
            or result.get("success") is False
            or result.get("is_successful") is False
        ):
            return True
        execution = result.get("execution")
        if isinstance(execution, list) and execution:
            first = execution[0] or {}
            if isinstance(first, dict) and (
                first.get("status") in ("failed", "error") or first.get("error")
            ):
                return True
    return False


def _step_error_message(step: dict[str, Any], action: dict[str, Any]) -> str | None:
    for key in ("error", "message", "failure_reason"):
        if action.get(key):
            return str(action[key])
    result = _load_json(step.get("last_execution_result"))
    if isinstance(result, dict):
        execution = result.get("execution")
        if isinstance(execution, list) and execution:
            first = execution[0] or {}
            if isinstance(first, dict):
                for key in ("error", "failure_reason", "message"):
                    if first.get(key):
                        return str(first[key])
        for key in ("error", "message", "failure_reason"):
            if result.get(key):
                return str(result[key])
    return None


def _fmt_video_offset(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    total = max(0, round(seconds))
    m, s = divmod(total, 60)
    return f"{m}:{s:02d}"


def _step_description(step: dict[str, Any], action: dict[str, Any]) -> str | None:
    thinking = (
        step.get("operator_native_thinking") or step.get("operator_raw_thinking") or ""
    ).strip()
    if thinking:
        return thinking if len(thinking) <= 260 else thinking[:260].rstrip() + "…"
    args = action.get("args") if isinstance(action.get("args"), dict) else {}
    target = (
        action.get("target_text")
        or action.get("target_description")
        or (args or {}).get("target_text")
        or (args or {}).get("target_description")
    )
    return str(target) if target else None


def _args_preview(args: Any) -> list[tuple[str, str]]:
    if not isinstance(args, dict):
        return []
    items: list[tuple[str, str]] = []
    for key, value in list(args.items())[:_ARGS_PREVIEW_LIMIT]:
        text = (
            value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        )
        if len(text) > _ARGS_VALUE_TRUNCATE:
            text = text[:_ARGS_VALUE_TRUNCATE] + "…"
        items.append((str(key), text))
    return items


def _build_session_view(session_id: str) -> dict[str, Any]:
    row = session_repo.get_session_by_id(session_id) or {"session_id": session_id}
    steps = step_repo.get_session_steps(session_id) or []
    checks = media_service.get_session_checks(session_id)

    status = _normalize_status(row.get("status"))
    start = row.get("start_time")
    end = row.get("end_time")
    duration_s = max(0.0, (end or time.time()) - start) if start else None

    device_info = _load_json(row.get("device_info")) or {}
    device_label = (
        (device_info.get("device_id") if isinstance(device_info, dict) else None)
        or (device_info.get("device_serial") if isinstance(device_info, dict) else None)
        or row.get("device_serial")
        or row.get("device_id")
        or "—"
    )

    model_info = _load_json(row.get("model_info"))
    model_label = model_info.get("name") if isinstance(model_info, dict) else None

    recording = session_repo.get_video_recording_for_session(session_id)
    recording_start = (recording or {}).get("start_time") or start

    final_report = None
    for step in reversed(steps):
        action = _step_action_object(step.get("action_taken"))
        if action.get("action") == "report_task_status":
            args = action.get("args") or {}
            final_report = {
                "status": str(args.get("status") or ""),
                "explanation": str(args.get("explanation") or ""),
            }
            break

    by_checkpoint: dict[str, dict[str, Any]] = {}
    for rec in checks.get("records") or []:
        cp = rec.get("checkpoint_id")
        if not cp:
            continue
        prev = by_checkpoint.get(cp)
        if not prev or (rec.get("ts") or 0) >= (prev.get("ts") or 0):
            by_checkpoint[cp] = rec
    checklist = []
    for cp, rec in by_checkpoint.items():
        verdicts = rec.get("verdicts") or []
        has_failed = any(v.get("status") == "failed" for v in verdicts)
        has_inconclusive = any(v.get("status") == "inconclusive" for v in verdicts)
        cp_status = "failed" if has_failed else "inconclusive" if has_inconclusive else "passed"
        fail_msg = next((v.get("message") for v in verdicts if v.get("status") == "failed"), None)
        checklist.append(
            {
                "label": rec.get("subgoal_text") or f"Checkpoint {cp[:8]}",
                "status": cp_status,
                "message": fail_msg,
            }
        )

    step_views = []
    errors: list[dict[str, Any]] = []
    prev_ts = start
    for idx, step in enumerate(steps):
        action = _step_action_object(step.get("action_taken"))
        action_name = str(action.get("action") or action.get("name") or "")
        ts = step.get("timestamp")
        step_duration = (ts - prev_ts) if (ts and prev_ts) else None
        if ts:
            prev_ts = ts

        result = _load_json(step.get("last_execution_result"))
        evidence_name = result.get("evidence_image_name") if isinstance(result, dict) else None
        image_name = evidence_name or step.get("post_image_name") or step.get("pre_image_name")

        is_failed = _step_is_failed(step, action)
        error_msg = _step_error_message(step, action) if is_failed else None
        step_number = step.get("step_number", idx + 1)
        if error_msg:
            errors.append({"step_number": step_number, "message": error_msg})

        video_offset = (ts - recording_start) if (ts and recording_start) else None

        step_views.append(
            {
                "number": step_number,
                "action_label": _action_label(action_name),
                "description": _step_description(step, action),
                "args": _args_preview(action.get("args")),
                "image": _image_data_uri(image_name),
                "timestamp": _fmt_datetime(ts),
                "duration": _fmt_duration(step_duration) if step_duration is not None else None,
                "video_offset": _fmt_video_offset(video_offset),
                "is_failed": is_failed,
                "error_message": error_msg,
            }
        )

    if status == "failed" and not errors and final_report and final_report.get("explanation"):
        errors.append({"step_number": None, "message": final_report["explanation"]})

    return {
        "session_id": session_id,
        "goal": row.get("initial_goal") or "Sem objetivo definido",
        "status": status,
        "status_label": _status_label(status),
        "device": device_label,
        "model": model_label,
        "start": _fmt_datetime(start),
        "end": _fmt_datetime(end),
        "duration": _fmt_duration(duration_s),
        "final_report": final_report,
        "checklist": checklist,
        "steps": step_views,
        "errors": errors,
    }


def build_report_data(session_ids: list[str]) -> dict[str, Any]:
    sessions = [_build_session_view(sid) for sid in session_ids]
    total = len(sessions)
    passed = sum(1 for s in sessions if s["status"] == "completed")
    failed = sum(1 for s in sessions if s["status"] in ("failed", "cancelled"))
    running = sum(1 for s in sessions if s["status"] == "running")
    pass_rate = round((passed / total) * 100, 1) if total else 0.0
    return {
        "generated_at": _fmt_datetime(time.time()),
        "total": total,
        "passed": passed,
        "failed": failed,
        "running": running,
        "pass_rate": pass_rate,
        "sessions": sessions,
    }


_REPORT_TEMPLATE = r"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>{{ title }}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root {
    --primary: #2563eb; --emerald: #059669; --emerald-light: #ecfdf5;
    --rose: #dc2626; --rose-light: #fef2f2; --amber: #d97706; --amber-light: #fffbeb;
    --text-main: #0f172a; --text-secondary: #475569; --text-muted: #94a3b8;
    --border: #e2e8f0; --bg: #f1f3f6; --card: #ffffff;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text-main);
    font-family: 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
  }
  header.report-header {
    background: var(--text-main); color: #fff; padding: 28px 32px;
  }
  header.report-header h1 { margin: 0 0 4px; font-size: 22px; }
  header.report-header .brand { color: #93c5fd; font-weight: 700; }
  header.report-header .meta { color: #cbd5e1; font-size: 13px; }

  .summary-grid {
    display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px;
    padding: 20px 32px; background: var(--card); border-bottom: 1px solid var(--border);
  }
  .summary-card {
    text-align: center; padding: 12px; border-radius: 10px; background: #f8fafc;
  }
  .summary-card .value { font-size: 22px; font-weight: 700; display: block; }
  .summary-card .label { font-size: 11px; color: var(--text-muted); text-transform: uppercase; letter-spacing: .03em; }
  .summary-card.pass .value { color: var(--emerald); }
  .summary-card.fail .value { color: var(--rose); }
  .summary-card.running .value { color: var(--primary); }

  main { max-width: 1100px; margin: 0 auto; padding: 24px 32px 60px; }

  nav.toc { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 18px; margin-bottom: 20px; }
  nav.toc h2 { margin: 0 0 10px; font-size: 13px; color: var(--text-muted); text-transform: uppercase; letter-spacing: .04em; }
  nav.toc a { display: flex; justify-content: space-between; gap: 10px; padding: 6px 0; font-size: 13px; color: var(--text-main); text-decoration: none; border-bottom: 1px dashed var(--border); }
  nav.toc a:last-child { border-bottom: none; }
  nav.toc .badge { font-weight: 700; font-size: 11px; }

  .session-card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; margin-bottom: 18px; overflow: hidden; }
  .session-card .session-head { padding: 16px 20px; cursor: pointer; border-left: 4px solid var(--border); }
  .session-card.status-completed .session-head { border-left-color: var(--emerald); }
  .session-card.status-failed .session-head, .session-card.status-cancelled .session-head { border-left-color: var(--rose); }
  .session-card.status-running .session-head { border-left-color: var(--primary); }

  .session-head .row-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
  .status-badge { font-size: 11.5px; font-weight: 700; padding: 3px 10px; border-radius: 999px; background: #f1f5f9; color: var(--text-secondary); }
  .status-completed .status-badge { background: var(--emerald-light); color: var(--emerald); }
  .status-failed .status-badge, .status-cancelled .status-badge { background: var(--rose-light); color: var(--rose); }
  .status-running .status-badge { background: #eff6ff; color: var(--primary); }

  .session-head h3 { margin: 0 0 8px; font-size: 16px; }
  .meta-row { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--text-secondary); }

  .session-body { padding: 0 20px 20px; display: none; }
  .session-card.open .session-body { display: block; }

  .block { background: #f8fafc; border-radius: 10px; padding: 14px 16px; margin-top: 14px; }
  .block h4 { margin: 0 0 8px; font-size: 12.5px; text-transform: uppercase; letter-spacing: .03em; color: var(--text-muted); }
  .block.errors { background: var(--rose-light); }
  .block.errors h4 { color: var(--rose); }
  .error-item { font-size: 13px; color: #7f1d1d; margin-bottom: 6px; }
  .error-item b { font-weight: 700; }

  .checklist-item { display: flex; gap: 8px; align-items: flex-start; font-size: 13px; margin-bottom: 6px; }
  .checklist-item .dot { flex-shrink: 0; width: 9px; height: 9px; border-radius: 50%; margin-top: 4px; }
  .checklist-item.passed .dot { background: var(--emerald); }
  .checklist-item.failed .dot { background: var(--rose); }
  .checklist-item.inconclusive .dot { background: var(--amber); }

  .steps-list { margin-top: 14px; }
  .step { display: flex; gap: 14px; padding: 14px 0; border-top: 1px solid var(--border); }
  .step:first-child { border-top: none; }
  .step.failed { background: var(--rose-light); border-radius: 10px; padding: 14px; }
  .step-num { flex-shrink: 0; width: 28px; height: 28px; border-radius: 50%; background: var(--text-main); color: #fff; display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700; }
  .step.failed .step-num { background: var(--rose); }
  .step-thumb { flex-shrink: 0; width: 90px; height: 160px; object-fit: cover; border-radius: 8px; border: 1px solid var(--border); background: #e2e8f0; }
  .step-info { flex: 1; min-width: 0; }
  .step-info .title-row { display: flex; justify-content: space-between; gap: 10px; align-items: baseline; }
  .step-info .action-label { font-weight: 700; font-size: 13.5px; }
  .step-info .timing { font-size: 11.5px; color: var(--text-muted); white-space: nowrap; }
  .step-description { margin: 6px 0 0; font-size: 12.5px; color: var(--text-secondary); line-height: 1.5; }
  .step-video-link { display: inline-flex; align-items: center; gap: 4px; margin-top: 6px; padding: 2px 10px; border-radius: 999px; border: 1px solid var(--border); background: #fff; color: var(--primary); font-size: 11.5px; font-weight: 600; }
  .step-args { margin-top: 6px; font-size: 12px; color: var(--text-secondary); }
  .step-args div { display: flex; gap: 6px; }
  .step-args b { color: var(--text-muted); font-weight: 600; min-width: 90px; }
  .step-error { margin-top: 6px; font-size: 12.5px; color: var(--rose); font-weight: 600; }

  .report-text { font-size: 13.5px; line-height: 1.6; white-space: pre-wrap; margin: 0; }

  footer { text-align: center; padding: 24px; color: var(--text-muted); font-size: 12px; }
  .chev { transition: transform .15s ease; }
  .session-card.open .chev { transform: rotate(180deg); }

  @media print {
    .session-body { display: block !important; }
    .chev { display: none; }
  }
</style>
</head>
<body>
  <header class="report-header">
    <h1><span class="brand">Artemis QA</span> · Relatório de Testes</h1>
    <div class="meta">Gerado em {{ data.generated_at }} · {{ data.total }} teste(s)</div>
  </header>

  <div class="summary-grid">
    <div class="summary-card"><span class="value">{{ data.total }}</span><span class="label">Total</span></div>
    <div class="summary-card pass"><span class="value">{{ data.passed }}</span><span class="label">Aprovados</span></div>
    <div class="summary-card fail"><span class="value">{{ data.failed }}</span><span class="label">Falhos</span></div>
    <div class="summary-card running"><span class="value">{{ data.running }}</span><span class="label">Rodando</span></div>
    <div class="summary-card"><span class="value">{{ data.pass_rate }}%</span><span class="label">Taxa de aprovação</span></div>
  </div>

  <main>
    <nav class="toc">
      <h2>Casos de teste</h2>
      {% for s in data.sessions %}
      <a href="#{{ s.session_id }}">
        <span>{{ s.goal }}</span>
        <span class="badge" style="color: {{ '#059669' if s.status == 'completed' else ('#2563eb' if s.status == 'running' else '#dc2626') }}">{{ s.status_label }}</span>
      </a>
      {% endfor %}
    </nav>

    {% for s in data.sessions %}
    <section class="session-card status-{{ s.status }}" id="{{ s.session_id }}">
      <div class="session-head" onclick="this.parentElement.classList.toggle('open')">
        <div class="row-top">
          <span class="status-badge">{{ s.status_label }}</span>
          <span class="chev">▾</span>
        </div>
        <h3>{{ s.goal }}</h3>
        <div class="meta-row">
          <span>📱 {{ s.device }}</span>
          {% if s.model %}<span>🤖 {{ s.model }}</span>{% endif %}
          <span>🕐 {{ s.start }}</span>
          <span>⏱ {{ s.duration }}</span>
        </div>
      </div>
      <div class="session-body">
        {% if s.final_report and s.final_report.explanation %}
        <div class="block">
          <h4>Resultado final</h4>
          <p class="report-text">{{ s.final_report.explanation }}</p>
        </div>
        {% endif %}

        {% if s.errors %}
        <div class="block errors">
          <h4>Erros</h4>
          {% for err in s.errors %}
          <div class="error-item">{% if err.step_number %}<b>Passo {{ err.step_number }}:</b> {% endif %}{{ err.message }}</div>
          {% endfor %}
        </div>
        {% endif %}

        {% if s.checklist %}
        <div class="block">
          <h4>Checklist de verificação</h4>
          {% for item in s.checklist %}
          <div class="checklist-item {{ item.status }}">
            <span class="dot"></span>
            <span>{{ item.label }}{% if item.message %} — {{ item.message }}{% endif %}</span>
          </div>
          {% endfor %}
        </div>
        {% endif %}

        <div class="steps-list">
          <h4 style="text-transform: uppercase; font-size: 12.5px; color: var(--text-muted); letter-spacing: .03em; margin: 14px 0 4px;">Passos executados ({{ s.steps|length }})</h4>
          {% for step in s.steps %}
          <div class="step {{ 'failed' if step.is_failed else '' }}">
            <div class="step-num">{{ step.number }}</div>
            {% if step.image %}<img class="step-thumb" src="{{ step.image }}" alt="Passo {{ step.number }}">{% endif %}
            <div class="step-info">
              <div class="title-row">
                <span class="action-label">{{ step.action_label }}</span>
                <span class="timing">{{ step.timestamp }}{% if step.duration %} · +{{ step.duration }}{% endif %}</span>
              </div>
              {% if step.description %}
              <p class="step-description">{{ step.description }}</p>
              {% endif %}
              {% if step.video_offset %}
              <span class="step-video-link">▶ {{ step.video_offset }} no vídeo</span>
              {% endif %}
              {% if step.args %}
              <div class="step-args">
                {% for k, v in step.args %}
                <div><b>{{ k }}</b><span>{{ v }}</span></div>
                {% endfor %}
              </div>
              {% endif %}
              {% if step.error_message %}
              <div class="step-error">⚠ {{ step.error_message }}</div>
              {% endif %}
            </div>
          </div>
          {% endfor %}
        </div>
      </div>
    </section>
    {% endfor %}
  </main>

  <footer>Relatório gerado automaticamente pelo Artemis QA em {{ data.generated_at }}</footer>

  <script>
    // Open the first session and any failed one by default.
    document.querySelectorAll('.session-card').forEach(function (card, idx) {
      if (idx === 0 || card.classList.contains('status-failed') || card.classList.contains('status-cancelled')) {
        card.classList.add('open');
      }
    });
  </script>
</body>
</html>
"""

_env = Environment(autoescape=True)
_template = _env.from_string(_REPORT_TEMPLATE)


def render_report_html(data: dict[str, Any], title: str) -> str:
    return _template.render(data=data, title=title)
