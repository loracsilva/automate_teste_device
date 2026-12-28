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
import { FlowLibraryService, Flow } from './flow-library.service';
import { AdoImportStateService, AdoCaseUi } from './ado-import-state.service';

export type ChainBoxKind = 'flow' | 'test';

export interface ChainBoxStep {
  step_no: number;
  action: string;
  expected_result?: string | null;
}

export interface ChainBox {
  uid: string;
  kind: ChainBoxKind;
  refId: string;
  label: string;
  goal: string;
  expectedOutput?: string | null;
  stepCount: number;
  steps: ChainBoxStep[];
  expanded: boolean;
}

interface SequenceResultItem {
  case_id: string;
  status: 'queued' | 'error';
  session_id?: string;
  error?: string;
}

/**
 * Holds the organogram chain: an ordered list of boxes, each either a
 * reusable "flow" (e.g. "Open the app") or an imported test case, dragged
 * into the order they must run in. The chain IS the execution order -- there
 * is no branching, just a single sequential queue, visualized as connected
 * boxes rather than a plain list.
 */
@Injectable({ providedIn: 'root' })
export class OrgChartStateService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly agentService = inject(AgentService);
  private readonly flowLibrary = inject(FlowLibraryService);
  private readonly adoState = inject(AdoImportStateService);

  public chain = signal<ChainBox[]>([]);
  public isRunning = signal<boolean>(false);
  public runError = signal<string | null>(null);
  public dragIndex: number | null = null;
  private uidCounter = 0;

  public availableFlows = computed(() => this.flowLibrary.flows());
  public availableTests = computed(() => this.adoState.allCases());

  public addFlow(flow: Flow): void {
    this.chain.update((chain) => [
      ...chain,
      {
        uid: `flow-${flow.id}-${this.uidCounter++}`,
        kind: 'flow',
        refId: flow.id,
        label: flow.name,
        goal: this.flowLibrary.buildFlowGoal(flow),
        stepCount: flow.steps.length,
        steps: flow.steps,
        expanded: false
      }
    ]);
  }

  public addTest(testCase: AdoCaseUi): void {
    this.chain.update((chain) => [
      ...chain,
      {
        uid: `test-${testCase.id}-${this.uidCounter++}`,
        kind: 'test',
        refId: testCase.id,
        label: testCase.case_title || testCase.title,
        goal: testCase.goal,
        expectedOutput: testCase.expected_output,
        stepCount: testCase.step_count,
        steps: testCase.steps,
        expanded: false
      }
    ]);
  }

  public removeBox(uid: string): void {
    this.chain.update((chain) => chain.filter((b) => b.uid !== uid));
  }

  /** Toggles a box's inline step list so the user can inspect what it will actually run. */
  public toggleBoxExpanded(uid: string): void {
    this.chain.update((chain) =>
      chain.map((b) => (b.uid === uid ? { ...b, expanded: !b.expanded } : b))
    );
  }

  public moveBox(index: number, delta: number): void {
    this.chain.update((chain) => {
      const target = index + delta;
      if (target < 0 || target >= chain.length) return chain;
      const next = [...chain];
      const [moved] = next.splice(index, 1);
      next.splice(target, 0, moved);
      return next;
    });
  }

  public onDragStart(index: number, event: DragEvent): void {
    this.dragIndex = index;
    event.dataTransfer?.setData('text/plain', String(index));
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
  }

  public onDragOver(event: DragEvent): void {
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
  }

  public onDrop(targetIndex: number, event: DragEvent): void {
    event.preventDefault();
    const sourceIndex = this.dragIndex;
    this.dragIndex = null;
    if (sourceIndex === null || sourceIndex === targetIndex) return;
    this.chain.update((chain) => {
      const next = [...chain];
      const [moved] = next.splice(sourceIndex, 1);
      next.splice(targetIndex, 0, moved);
      return next;
    });
  }

  public onDragEnd(): void {
    this.dragIndex = null;
  }

  public clearChain(): void {
    this.chain.set([]);
    this.runError.set(null);
  }

  /** Submits the chain in its current order. Only jumps to the Tarefa tab once at least one box is confirmed queued. */
  public runSequence(): void {
    const items = this.chain();
    if (items.length === 0) return;

    this.isRunning.set(true);
    this.runError.set(null);
    const total = items.length;
    const payload = {
      items: items.map((box, idx) => ({
        id: box.uid,
        label: box.label,
        kind: box.kind,
        goal: box.goal,
        expected_output: box.expectedOutput || null,
        order_index: idx + 1,
        sequence_total: total
      }))
    };

    this.http.post<{ results: SequenceResultItem[] }>('/api/test-import/sequence/run', payload).subscribe({
      next: (res) => {
        this.isRunning.set(false);
        const results = res?.results || [];
        const firstQueued = results.find((r) => r.status === 'queued' && r.session_id);
        if (!firstQueued) {
          this.runError.set(results[0]?.error || 'Falha ao enfileirar a sequência.');
          return;
        }
        this.agentService.selectSession(firstQueued.session_id!, false);
        this.agentService.openVideoPlayer(firstQueued.session_id!, undefined, undefined, undefined, undefined, true);
        this.router.navigateByUrl('/tarefa');
      },
      error: (err) => {
        this.isRunning.set(false);
        this.runError.set(err?.error?.detail || 'Falha ao executar a sequência.');
      }
    });
  }
}
