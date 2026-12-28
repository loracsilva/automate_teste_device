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

import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { AgentService } from './agent.service';

export interface AdoStep {
  step_no: number;
  action: string;
  expected_result: string;
}

export type CaseRunStatus = 'idle' | 'queued' | 'running' | 'done' | 'failed' | 'error' | 'cancelled';

export interface AdoCaseUi {
  id: string;
  title: string;
  case_title: string;
  us_key: string;
  us_title: string;
  area_path?: string | null;
  priority?: string | null;
  step_count: number;
  steps: AdoStep[];
  goal: string;
  expected_output: string;
  // Local-only UI/execution state:
  selected: boolean;
  expanded: boolean;
  context: string;
  testData: string;
  runStatus: CaseRunStatus;
  runError?: string;
  sessionId?: string;
}

/** One "plano" card: a User Story with its ordered cases (array order = execution sequence). */
export interface UsGroupUi {
  usKey: string;
  usTitle: string;
  expanded: boolean;
  cases: AdoCaseUi[];
}

interface RunResultItem {
  case_id: string;
  status: 'queued' | 'error';
  session_id?: string;
  error?: string;
}

export interface Readiness {
  ok: boolean;
  missing: string[];
}

export interface GroupStatusSummary {
  total: number;
  queued: number;
  running: number;
  done: number;
  failed: number;
}

/**
 * Holds the ADO import tree (US "plano" groups -> cases), a single global
 * context/test-data pair applied to every case, and execution state as
 * app-wide signals so the "Importação ADO" tab survives navigation.
 */
@Injectable({ providedIn: 'root' })
export class AdoImportStateService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly agentService = inject(AgentService);

  public isParsing = signal<boolean>(false);
  public isRunning = signal<boolean>(false);
  public isCancelling = signal<boolean>(false);
  public parseError = signal<string | null>(null);
  public groups = signal<UsGroupUi[]>([]);

  public dragGroupKey: string | null = null;
  public dragIndex: number | null = null;
  private pollHandle: ReturnType<typeof setInterval> | null = null;

  /** Single context/massa pair applied to every case in every plan. */
  public globalContext = signal<string>('');
  public globalTestData = signal<string>('');

  constructor() {
    // Re-hydrate the last import from the backend so it is available again
    // after a reload / new tab, not just for the tab that uploaded it.
    this.http
      .get<{ user_stories: Array<{ us_key: string; us_title: string; cases: AdoCaseUi[] }> }>(
        '/api/test-import/ado/current'
      )
      .subscribe({
        next: (res) => {
          const userStories = res?.user_stories || [];
          if (userStories.length > 0) {
            this.groups.set(this._buildGroups(userStories));
          }
        },
        error: () => {}
      });
  }

  public hasData = computed(() => this.groups().length > 0);

  public allCases = computed(() => this.groups().flatMap((g) => g.cases));

  public selectedCases = computed(() => this.allCases().filter((c) => c.selected));

  public allSelected = computed(() => {
    const all = this.allCases();
    return all.length > 0 && all.every((c) => c.selected);
  });

  public hasActiveRun = computed(() =>
    this.allCases().some((c) => c.runStatus === 'queued' || c.runStatus === 'running')
  );

  public groupStatus(g: UsGroupUi): GroupStatusSummary {
    const summary: GroupStatusSummary = { total: g.cases.length, queued: 0, running: 0, done: 0, failed: 0 };
    for (const c of g.cases) {
      if (c.runStatus === 'queued') summary.queued++;
      else if (c.runStatus === 'running') summary.running++;
      else if (c.runStatus === 'done') summary.done++;
      else if (c.runStatus === 'failed' || c.runStatus === 'error') summary.failed++;
    }
    return summary;
  }

  // ---- Upload / parse ----

  /** Parses and imports a spreadsheet, merging its groups/cases onto whatever
   * was already imported -- a second import never erases the first one's data. */
  public parseFile(file: File): Promise<boolean> {
    this.isParsing.set(true);
    this.parseError.set(null);

    const formData = new FormData();
    formData.append('file', file);

    return new Promise((resolve) => {
      this.http
        .post<{ user_stories: Array<{ us_key: string; us_title: string; cases: AdoCaseUi[] }> }>(
          '/api/test-import/ado/parse',
          formData
        )
        .subscribe({
          next: (res) => {
            this.groups.set(this._buildGroups(res?.user_stories || []));
            this.isParsing.set(false);
            resolve(true);
          },
          error: (err) => {
            this.parseError.set(err?.error?.detail || 'Falha ao processar a planilha.');
            this.isParsing.set(false);
            resolve(false);
          }
        });
    });
  }

  private _buildGroups(userStories: Array<{ us_key: string; us_title: string; cases: AdoCaseUi[] }>): UsGroupUi[] {
    return userStories.map((g) => ({
      usKey: g.us_key,
      usTitle: g.us_title,
      // All plans start expanded so every imported test case shows as its own
      // card right away, instead of being hidden behind a collapsed US group.
      expanded: true,
      cases: (g.cases || []).map((c) => ({
        ...c,
        selected: true,
        expanded: false,
        context: '',
        testData: '',
        runStatus: 'idle' as CaseRunStatus
      }))
    }));
  }

  /** Clears every imported plan/case -- an explicit, full reset. */
  public resetImport(): void {
    this.stopPolling();
    this.groups.set([]);
    this.globalContext.set('');
    this.globalTestData.set('');
    this.parseError.set(null);
    this.http.delete('/api/test-import/ado/current').subscribe({ error: () => {} });
  }

  /** CRUD delete: removes a single imported case, leaving the rest untouched. */
  public deleteCase(caseId: string): void {
    this.groups.update((groups) =>
      groups
        .map((g) => ({ ...g, cases: g.cases.filter((c) => c.id !== caseId) }))
        .filter((g) => g.cases.length > 0)
    );
    this.http.delete(`/api/test-import/ado/case/${encodeURIComponent(caseId)}`).subscribe({ error: () => {} });
  }

  /** CRUD delete: removes a whole imported plan (User Story group) and its cases. */
  public deleteGroup(usKey: string): void {
    this.groups.update((groups) => groups.filter((g) => g.usKey !== usKey));
    this.http.delete(`/api/test-import/ado/group/${encodeURIComponent(usKey)}`).subscribe({ error: () => {} });
  }

  // ---- Plan cards (US groups) ----

  public toggleGroupExpanded(usKey: string): void {
    this.groups.update((groups) =>
      groups.map((g) => (g.usKey === usKey ? { ...g, expanded: !g.expanded } : g))
    );
  }

  public toggleCaseExpanded(caseId: string): void {
    this.groups.update((groups) =>
      groups.map((g) => ({
        ...g,
        cases: g.cases.map((c) => (c.id === caseId ? { ...c, expanded: !c.expanded } : c))
      }))
    );
  }

  public toggleCaseSelected(caseId: string): void {
    this.groups.update((groups) =>
      groups.map((g) => ({
        ...g,
        cases: g.cases.map((c) => (c.id === caseId ? { ...c, selected: !c.selected } : c))
      }))
    );
  }

  public toggleGroupSelected(usKey: string): void {
    this.groups.update((groups) =>
      groups.map((g) => {
        if (g.usKey !== usKey) return g;
        const allOn = g.cases.every((c) => c.selected);
        return { ...g, cases: g.cases.map((c) => ({ ...c, selected: !allOn })) };
      })
    );
  }

  public isGroupFullySelected(g: UsGroupUi): boolean {
    return g.cases.length > 0 && g.cases.every((c) => c.selected);
  }

  public toggleSelectAll(): void {
    const target = !this.allSelected();
    this.groups.update((groups) =>
      groups.map((g) => ({ ...g, cases: g.cases.map((c) => ({ ...c, selected: target })) }))
    );
  }

  /** Minimum-info readiness diagnostic for a case: scenario (goal), steps, and test data ("massa"). */
  public caseReadiness(c: AdoCaseUi): Readiness {
    const missing: string[] = [];
    if (!c.goal || !c.goal.trim()) missing.push('cenário');
    if (!c.step_count || c.step_count <= 0) missing.push('passo a passo');
    const massa = [this.globalTestData().trim(), c.testData?.trim()].filter(Boolean).join(' ');
    if (!massa) missing.push('massa de teste');
    return { ok: missing.length === 0, missing };
  }

  // ---- Reordering cases within a plan (drag & drop defines execution order) ----

  public onDragStart(usKey: string, index: number, event: DragEvent): void {
    this.dragGroupKey = usKey;
    this.dragIndex = index;
    event.dataTransfer?.setData('text/plain', String(index));
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
  }

  public onDragOver(event: DragEvent): void {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
  }

  public onDrop(usKey: string, targetIndex: number, event: DragEvent): void {
    event.preventDefault();
    const sourceIndex = this.dragIndex;
    const sourceGroup = this.dragGroupKey;
    this.dragIndex = null;
    this.dragGroupKey = null;
    if (sourceGroup !== usKey || sourceIndex === null || sourceIndex === targetIndex) return;
    this.groups.update((groups) =>
      groups.map((g) => {
        if (g.usKey !== usKey) return g;
        const next = [...g.cases];
        const [moved] = next.splice(sourceIndex, 1);
        next.splice(targetIndex, 0, moved);
        return { ...g, cases: next };
      })
    );
  }

  public onDragEnd(): void {
    this.dragIndex = null;
    this.dragGroupKey = null;
  }

  public moveInGroup(usKey: string, index: number, delta: number): void {
    this.groups.update((groups) =>
      groups.map((g) => {
        if (g.usKey !== usKey) return g;
        const target = index + delta;
        if (target < 0 || target >= g.cases.length) return g;
        const next = [...g.cases];
        const [moved] = next.splice(index, 1);
        next.splice(target, 0, moved);
        return { ...g, cases: next };
      })
    );
  }

  // ---- Execution ----

  /** Runs a single case immediately, independent of the current selection. Jumps to the Tarefa tab only once it is confirmed queued. */
  public runOne(targetCase: AdoCaseUi): void {
    this.submitCases([targetCase]);
  }

  /** Runs every selected case of one plan, in its current (drag-and-drop-defined) order. Jumps to the Tarefa tab only once it is confirmed queued. */
  public runGroup(g: UsGroupUi): void {
    const ordered = g.cases.filter((c) => c.selected);
    if (ordered.length === 0) return;
    this.submitCases(ordered);
  }

  /** Runs every selected case across every plan, each plan's cases in its own order, plans in card order. Jumps to the Tarefa tab only once it is confirmed queued. */
  public runAllSelected(): void {
    const ordered = this.groups().flatMap((g) => g.cases.filter((c) => c.selected));
    if (ordered.length === 0) return;
    this.submitCases(ordered);
  }

  /** Sends the user to the Tarefa (task queue / execution) tab, where the sequential run can be watched. */
  private goToExecutionTab(): void {
    this.router.navigateByUrl('/tarefa');
  }

  private submitCases(cases: AdoCaseUi[]): void {
    this.isRunning.set(true);
    this.parseError.set(null);

    const ids = new Set(cases.map((c) => c.id));
    this.groups.update((groups) =>
      groups.map((g) => ({
        ...g,
        cases: g.cases.map((c) => (ids.has(c.id) ? { ...c, runStatus: 'queued' as CaseRunStatus, runError: undefined } : c))
      }))
    );

    const globalContext = this.globalContext().trim();
    const globalTestData = this.globalTestData().trim();
    const total = cases.length;
    const payload = {
      cases: cases.map((c, idx) => {
        const mergedContext = [globalContext, c.context?.trim()].filter(Boolean).join('\n\n');
        const mergedTestData = [globalTestData, c.testData?.trim()].filter(Boolean).join('\n\n');
        return {
          id: c.id,
          title: c.title,
          case_title: c.case_title,
          us_key: c.us_key,
          us_title: c.us_title,
          goal: c.goal,
          expected_output: c.expected_output,
          area_path: c.area_path,
          priority: c.priority,
          steps: c.steps,
          context: mergedContext || null,
          test_data: mergedTestData || null,
          order_index: total > 1 ? idx + 1 : null,
          sequence_total: total > 1 ? total : null
        };
      })
    };

    this.http.post<{ results: RunResultItem[] }>('/api/test-import/ado/run', payload).subscribe({
      next: (res) => {
        const results = res?.results || [];
        const byId = new Map(results.map((r) => [r.case_id, r]));
        this.groups.update((groups) =>
          groups.map((g) => ({
            ...g,
            cases: g.cases.map((c) => {
              const r = byId.get(c.id);
              if (!r) return c;
              return r.status === 'error'
                ? { ...c, runStatus: 'error' as CaseRunStatus, runError: r.error }
                : { ...c, runStatus: 'queued' as CaseRunStatus, sessionId: r.session_id };
            })
          }))
        );
        this.isRunning.set(false);
        this.startPolling();

        // Only move to the Tarefa tab and mirror the device screen once at
        // least one case was actually accepted into the queue. If every case
        // was rejected (e.g. device locked), stay on this page so the user
        // sees the per-case error instead of an empty/broken execution view.
        const firstQueued = results.find((r) => r.status === 'queued' && r.session_id);
        if (firstQueued?.session_id) {
          this.agentService.selectSession(firstQueued.session_id, false);
          this.agentService.openVideoPlayer(firstQueued.session_id, undefined, undefined, undefined, undefined, true);
          this.goToExecutionTab();
        }
      },
      error: (err) => {
        this.parseError.set(err?.error?.detail || 'Falha ao executar os casos de teste.');
        this.isRunning.set(false);
        this.groups.update((groups) =>
          groups.map((g) => ({
            ...g,
            cases: g.cases.map((c) =>
              ids.has(c.id) ? { ...c, runStatus: 'error' as CaseRunStatus, runError: err?.error?.detail || 'Falha de rede' } : c
            )
          }))
        );
      }
    });
  }

  /** Aborts whatever is currently running/queued on the device, clearing the whole batch. */
  public cancelExecution(): void {
    this.isCancelling.set(true);
    this.http.post('/api/stop', { all: true }).subscribe({
      next: () => {
        this.isCancelling.set(false);
        this.stopPolling();
        this.groups.update((groups) =>
          groups.map((g) => ({
            ...g,
            cases: g.cases.map((c) =>
              c.runStatus === 'queued' || c.runStatus === 'running' ? { ...c, runStatus: 'cancelled' as CaseRunStatus } : c
            )
          }))
        );
      },
      error: () => this.isCancelling.set(false)
    });
  }

  private startPolling(): void {
    this.stopPolling();
    this.pollHandle = setInterval(() => this.pollSessionStatus(), 3000);
  }

  private stopPolling(): void {
    if (this.pollHandle) {
      clearInterval(this.pollHandle);
      this.pollHandle = null;
    }
  }

  private pollSessionStatus(): void {
    const pending = this.allCases().filter(
      (c) => c.sessionId && (c.runStatus === 'queued' || c.runStatus === 'running')
    );
    if (pending.length === 0) {
      this.stopPolling();
      return;
    }
    this.http.get<Array<{ session_id: string; status?: string }>>('/api/sessions').subscribe({
      next: (sessions) => {
        const statusBySession = new Map(sessions.map((s) => [s.session_id, s.status]));
        this.groups.update((groups) =>
          groups.map((g) => ({
            ...g,
            cases: g.cases.map((c) => {
              if (!c.sessionId) return c;
              const raw = (statusBySession.get(c.sessionId) || '').toLowerCase();
              if (!raw) return c;
              if (raw === 'completed' || raw === 'done' || raw === 'pass') return { ...c, runStatus: 'done' as CaseRunStatus };
              if (raw === 'failed' || raw === 'error') return { ...c, runStatus: 'failed' as CaseRunStatus };
              if (raw === 'cancelled' || raw === 'canceled' || raw === 'stopped') {
                return { ...c, runStatus: 'cancelled' as CaseRunStatus };
              }
              if (raw === 'running') return { ...c, runStatus: 'running' as CaseRunStatus };
              return c;
            })
          }))
        );
      }
    });
  }

  public statusLabel(status: CaseRunStatus): string {
    switch (status) {
      case 'queued': return 'Na fila';
      case 'running': return 'Em execução';
      case 'done': return 'Aprovado';
      case 'failed': return 'Falhou';
      case 'error': return 'Erro ao enfileirar';
      case 'cancelled': return 'Cancelado';
      default: return '';
    }
  }

  private static readonly ERROR_PATTERNS: Array<{ test: RegExp; label: string; message: string }> = [
    {
      test: /is locked/i,
      label: 'Dispositivo bloqueado',
      message: 'O dispositivo Android está com a tela bloqueada. Desbloqueie e deixe na tela inicial antes de executar o teste.'
    },
    {
      test: /no device|device not found|not connected|nenhum dispositivo/i,
      label: 'Nenhum dispositivo',
      message: 'Nenhum dispositivo Android conectado/disponível para executar o teste.'
    },
    {
      test: /is busy|already in use|locked by another/i,
      label: 'Dispositivo ocupado',
      message: 'O dispositivo já está sendo usado por outra execução em andamento.'
    }
  ];

  /** Short badge label for a case in error state: shows the real cause when recognized, otherwise the generic label. */
  public caseErrorBadge(c: AdoCaseUi): string {
    if (c.runStatus !== 'error' || !c.runError) return this.statusLabel(c.runStatus);
    const match = AdoImportStateService.ERROR_PATTERNS.find((p) => p.test.test(c.runError!));
    return match ? match.label : this.statusLabel(c.runStatus);
  }

  /** Detailed, Portuguese explanation of the real cause of a case's error, for display under the case row. */
  public caseErrorDetail(c: AdoCaseUi): string {
    if (!c.runError) return '';
    const match = AdoImportStateService.ERROR_PATTERNS.find((p) => p.test.test(c.runError!));
    return match ? match.message : `Erro: ${c.runError}`;
  }
}
