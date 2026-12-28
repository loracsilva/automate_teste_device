/**
 * Copyright 2026 Google LLC
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

import { Component, ChangeDetectionStrategy, inject, signal, computed, OnInit, ViewChild, ElementRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';

import { Session } from '../../core/models/session.model';
import { StepItemData } from '../../core/models/stream.model';
import {
  formatImageUrl,
  isActionFailed,
  getActionErrorMessage,
  getActionObject,
  getActionTargetText
} from '../../utils/action-formatter.util';

type StatusFilter = 'all' | 'completed' | 'failed' | 'running' | 'cancelled';

interface CheckVerdict {
  kind?: string;
  status?: 'passed' | 'failed' | 'inconclusive' | string;
  message?: string;
}

interface CheckRecord {
  checkpoint_id?: string;
  subgoal_text?: string;
  anchor_step_id?: string | null;
  verdicts?: CheckVerdict[];
  ts?: number;
}

interface ChecklistItem {
  id: string;
  label: string;
  status: 'passed' | 'failed' | 'inconclusive';
  message?: string;
}

interface EvidenceItem {
  stepId: string;
  stepNumber: number;
  imageUrl: string;
  label: string;
  isHighlight: boolean;
  timestamp?: number;
}

interface TimelineStep {
  stepId: string;
  stepNumber: number;
  actionLabel: string;
  description: string | null;
  imageUrl: string | null;
  timestamp?: number;
  durationSeconds: number | null;
  videoOffsetSeconds: number | null;
  isFailed: boolean;
  errorMessage: string | null;
}

interface ErrorEntry {
  stepNumber: number | null;
  message: string;
}

interface VideoResponse {
  status?: 'processing' | 'ready' | 'failed' | 'unavailable';
  has_video: boolean;
  video_url: string | null;
  recording_start_time?: number | null;
}

const PRINCIPAL_ACTIONS = new Set([
  'report_task_status',
  'tap',
  'type_text',
  'swipe',
  'open_app',
  'launch_app',
  'ask_explorer'
]);

@Component({
  selector: 'app-results',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './results.component.html',
  styleUrls: ['./results.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class ResultsComponent implements OnInit {
  private readonly http = inject(HttpClient);

  @ViewChild('videoPlayerEl') videoPlayerEl?: ElementRef<HTMLVideoElement>;

  public readonly formatImageUrl = formatImageUrl;

  // ---- Session list state ----
  public sessions = signal<Session[]>([]);
  public isLoadingList = signal<boolean>(true);
  public statusFilter = signal<StatusFilter>('all');
  public searchQuery = signal<string>('');
  public selectedSessionId = signal<string | null>(null);

  // ---- Detail panel state ----
  public isLoadingDetail = signal<boolean>(false);
  public steps = signal<StepItemData[]>([]);
  public checkRecords = signal<CheckRecord[]>([]);
  public video = signal<VideoResponse | null>(null);
  public lightboxImage = signal<string | null>(null);

  public filteredSessions = computed(() => {
    const filter = this.statusFilter();
    const query = this.searchQuery().trim().toLowerCase();
    return this.sessions().filter((s) => {
      const normalizedStatus = this.normalizeStatus(s.status);
      if (filter !== 'all' && normalizedStatus !== filter) return false;
      if (query && !(s.initial_goal || '').toLowerCase().includes(query)) return false;
      return true;
    });
  });

  public summary = computed(() => {
    const list = this.sessions();
    const total = list.length;
    let passed = 0;
    let failed = 0;
    let running = 0;
    for (const s of list) {
      const st = this.normalizeStatus(s.status);
      if (st === 'completed') passed++;
      else if (st === 'failed' || st === 'cancelled') failed++;
      else if (st === 'running') running++;
    }
    return { total, passed, failed, running };
  });

  public selectedSession = computed(() => {
    const id = this.selectedSessionId();
    if (!id) return null;
    return this.sessions().find((s) => s.session_id === id) || null;
  });

  /** The agent's own natural-language report for the task, from the final `report_task_status` step. */
  public finalReport = computed<{ status: string; explanation: string } | null>(() => {
    const steps = this.steps();
    for (let i = steps.length - 1; i >= 0; i--) {
      const action = steps[i]?.action_taken;
      if (action?.action === 'report_task_status' && action?.args) {
        return {
          status: String(action.args.status || ''),
          explanation: String(action.args.explanation || '')
        };
      }
    }
    return null;
  });

  /** Checker checkpoints collapsed to their latest verdict each — the "what passed" checklist. */
  public checklist = computed<ChecklistItem[]>(() => {
    const byCheckpoint = new Map<string, CheckRecord>();
    for (const rec of this.checkRecords()) {
      if (!rec.checkpoint_id) continue;
      const prev = byCheckpoint.get(rec.checkpoint_id);
      if (!prev || (rec.ts || 0) >= (prev.ts || 0)) {
        byCheckpoint.set(rec.checkpoint_id, rec);
      }
    }
    const items: ChecklistItem[] = [];
    for (const [id, rec] of byCheckpoint) {
      const verdicts = rec.verdicts || [];
      const hasFailed = verdicts.some((v) => v.status === 'failed');
      const hasInconclusive = verdicts.some((v) => v.status === 'inconclusive');
      const status: ChecklistItem['status'] = hasFailed ? 'failed' : hasInconclusive ? 'inconclusive' : 'passed';
      const failMsg = verdicts.find((v) => v.status === 'failed')?.message;
      items.push({
        id,
        label: rec.subgoal_text || `Checkpoint ${id.slice(0, 8)}`,
        status,
        message: failMsg
      });
    }
    return items;
  });

  /** Screenshot evidence per step; steps with a "principal" action are marked as highlights. */
  public evidence = computed<EvidenceItem[]>(() => {
    const seen = new Set<string>();
    const items: EvidenceItem[] = [];
    const steps = this.steps();
    steps.forEach((step, idx) => {
      const evidenceName = (step.last_execution_result as any)?.evidence_image_name;
      const imgName = evidenceName || step.post_image_name || step.pre_image_name;
      if (!imgName) return;
      const url = formatImageUrl(imgName);
      if (!url || seen.has(url)) return;
      seen.add(url);
      const actionName = String(step.action_taken?.action || step.action_taken?.name || '');
      const isLast = idx === steps.length - 1;
      items.push({
        stepId: step.step_id,
        stepNumber: step.step_number ?? idx + 1,
        imageUrl: url,
        label: actionName ? this.actionLabel(actionName) : `Passo ${step.step_number ?? idx + 1}`,
        isHighlight: isLast || PRINCIPAL_ACTIONS.has(actionName),
        timestamp: step.timestamp
      });
    });
    return items;
  });

  public highlightedEvidence = computed(() => this.evidence().filter((e) => e.isHighlight));

  /** Every step in order, with its screenshot, description, on-screen outcome, per-step duration, video timestamp and error (if any). */
  public stepsTimeline = computed<TimelineStep[]>(() => {
    const steps = this.steps();
    const recordingStart = this.video()?.recording_start_time;
    const items: TimelineStep[] = [];
    let prevTs: number | undefined = this.selectedSession()?.start_time;
    steps.forEach((step, idx) => {
      const actionObj = getActionObject(step.action_taken);
      const actionName = String(actionObj?.action || actionObj?.name || '');
      const evidenceName = (step.last_execution_result as any)?.evidence_image_name;
      const imgName = evidenceName || step.post_image_name || step.pre_image_name;
      const failed = isActionFailed(step.action_taken, step);
      const ts = step.timestamp;
      const durationSeconds = ts && prevTs ? Math.max(0, ts - prevTs) : null;
      if (ts) prevTs = ts;

      const thinking = (step.operator_native_thinking || step.operator_raw_thinking || '').trim();
      let description: string | null = thinking ? this.truncateText(thinking, 260) : null;
      if (!description) {
        const target = getActionTargetText(step.action_taken);
        description = target ? target : null;
      }

      const videoOffsetSeconds = ts && recordingStart ? Math.max(0, ts - recordingStart) : null;

      items.push({
        stepId: step.step_id,
        stepNumber: step.step_number ?? idx + 1,
        actionLabel: actionName ? this.actionLabel(actionName) : `Passo ${step.step_number ?? idx + 1}`,
        description,
        imageUrl: formatImageUrl(imgName),
        timestamp: ts,
        durationSeconds,
        videoOffsetSeconds,
        isFailed: failed,
        errorMessage: failed ? getActionErrorMessage(step.action_taken, step) : null
      });
    });
    return items;
  });

  /** Flat list of everything that went wrong in this run, surfaced up top. */
  public runErrors = computed<ErrorEntry[]>(() => {
    const errors: ErrorEntry[] = [];
    for (const step of this.stepsTimeline()) {
      if (step.isFailed && step.errorMessage) {
        errors.push({ stepNumber: step.stepNumber, message: step.errorMessage });
      }
    }
    const report = this.finalReport();
    if (errors.length === 0 && report && report.status !== 'completed' && report.explanation) {
      errors.push({ stepNumber: null, message: report.explanation });
    }
    return errors;
  });

  public isExporting = signal<boolean>(false);

  ngOnInit(): void {
    this.loadSessions();
  }

  public loadSessions(): void {
    this.isLoadingList.set(true);
    this.http.get<Session[]>('/api/sessions').subscribe({
      next: (data) => {
        this.sessions.set(data || []);
        this.isLoadingList.set(false);
        if (!this.selectedSessionId() && data && data.length > 0) {
          this.selectSession(data[0].session_id);
        }
      },
      error: () => {
        this.isLoadingList.set(false);
      }
    });
  }

  public setFilter(filter: StatusFilter): void {
    this.statusFilter.set(filter);
  }

  public onSearchChange(value: string): void {
    this.searchQuery.set(value);
  }

  public selectSession(sessionId: string): void {
    if (this.selectedSessionId() === sessionId) return;
    this.selectedSessionId.set(sessionId);
    this.isLoadingDetail.set(true);
    this.steps.set([]);
    this.checkRecords.set([]);
    this.video.set(null);

    this.http.get<StepItemData[]>(`/api/sessions/${sessionId}/steps`).subscribe({
      next: (steps) => this.steps.set(steps || []),
      error: () => this.steps.set([])
    });

    this.http.get<{ records?: CheckRecord[] }>(`/api/sessions/${sessionId}/checks`).subscribe({
      next: (res) => this.checkRecords.set(res?.records || []),
      error: () => this.checkRecords.set([])
    });

    this.http.get<VideoResponse>(`/api/sessions/${sessionId}/video`).subscribe({
      next: (res) => {
        this.video.set(res || null);
        this.isLoadingDetail.set(false);
      },
      error: () => this.isLoadingDetail.set(false)
    });
  }

  public openLightbox(url: string): void {
    this.lightboxImage.set(url);
  }

  public closeLightbox(): void {
    this.lightboxImage.set(null);
  }

  public normalizeStatus(status?: string): StatusFilter {
    const s = (status || '').toLowerCase();
    if (s === 'completed' || s === 'done' || s === 'pass') return 'completed';
    if (s === 'failed' || s === 'error') return 'failed';
    if (s === 'cancelled' || s === 'canceled' || s === 'stopped') return 'cancelled';
    if (s === 'running' || s === 'pending' || s === 'paused') return 'running';
    return 'failed';
  }

  public statusLabel(status?: string): string {
    switch (this.normalizeStatus(status)) {
      case 'completed': return 'Aprovado';
      case 'failed': return 'Falhou';
      case 'cancelled': return 'Cancelado';
      case 'running': return 'Em execução';
      default: return status || '—';
    }
  }

  public formatDuration(session: Session): string {
    const start = session.start_time;
    const end = session.end_time;
    if (!start) return '—';
    const seconds = Math.max(0, (end || Date.now() / 1000) - start);
    const m = Math.floor(seconds / 60);
    const s = Math.floor(seconds % 60);
    return m > 0 ? `${m}m ${s}s` : `${s}s`;
  }

  public formatDate(epochSeconds?: number): string {
    if (!epochSeconds) return '—';
    return new Date(epochSeconds * 1000).toLocaleString('pt-BR');
  }

  public formatTime(epochSeconds?: number): string {
    if (!epochSeconds) return '—';
    return new Date(epochSeconds * 1000).toLocaleTimeString('pt-BR');
  }

  public formatStepDuration(seconds: number | null): string | null {
    if (seconds === null || seconds === undefined) return null;
    if (seconds < 1) return '<1s';
    return `+${Math.round(seconds)}s`;
  }

  /** mm:ss position of a step's screenshot inside the session recording. */
  public formatVideoOffset(seconds: number | null): string | null {
    if (seconds === null || seconds === undefined) return null;
    const total = Math.round(seconds);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  }

  /** Jumps the session recording to the moment a given step's screenshot was taken. */
  public seekVideoTo(seconds: number | null): void {
    if (seconds === null || seconds === undefined) return;
    const videoEl = this.videoPlayerEl?.nativeElement;
    if (!videoEl) return;
    videoEl.currentTime = seconds;
    videoEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  private truncateText(text: string, maxLength: number): string {
    if (text.length <= maxLength) return text;
    return `${text.slice(0, maxLength).trim()}…`;
  }

  /** Downloads a self-contained HTML test report for the given sessions (or every filtered session when omitted). */
  public exportReport(sessionIds?: string[]): void {
    const ids = sessionIds && sessionIds.length > 0 ? sessionIds : this.filteredSessions().map((s) => s.session_id);
    if (ids.length === 0) return;
    this.isExporting.set(true);
    const url = `/api/reports/export?session_ids=${encodeURIComponent(ids.join(','))}`;
    const link = document.createElement('a');
    link.href = url;
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => this.isExporting.set(false), 800);
  }

  public exportSelectedSessionReport(): void {
    const id = this.selectedSessionId();
    if (id) this.exportReport([id]);
  }

  private actionLabel(action: string): string {
    const map: Record<string, string> = {
      report_task_status: 'Resultado final',
      tap: 'Toque na tela',
      type_text: 'Digitação de texto',
      swipe: 'Deslizar',
      open_app: 'Abrir app',
      launch_app: 'Abrir app',
      manage_app: 'Gerenciar app',
      ask_explorer: 'Busca de elemento',
      wait: 'Aguardar',
      wait_for_delay: 'Aguardar',
      key_event: 'Tecla do sistema',
      long_press: 'Toque longo',
      scroll: 'Rolagem',
      take_screenshot: 'Captura de tela'
    };
    if (map[action]) return map[action];
    return action.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());
  }
}
