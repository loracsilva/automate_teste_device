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

import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';

export interface FlowStep {
  step_no: number;
  action: string;
  expected_result?: string | null;
}

export interface Flow {
  id: string;
  name: string;
  steps: FlowStep[];
  created_at: number;
  updated_at: number;
}

/**
 * Reusable "flow" blocks (e.g. "Open the app"), created independently of any
 * import, that serve as prerequisite building blocks on the flow-chart
 * execution-order screen alongside imported test cases.
 */
@Injectable({ providedIn: 'root' })
export class FlowLibraryService {
  private readonly http = inject(HttpClient);

  public flows = signal<Flow[]>([]);
  public isLoading = signal<boolean>(false);
  public error = signal<string | null>(null);

  public fetchFlows(): void {
    this.isLoading.set(true);
    this.http.get<{ flows: Flow[] }>('/api/flows').subscribe({
      next: (res) => {
        this.flows.set(res?.flows || []);
        this.isLoading.set(false);
      },
      error: () => {
        this.isLoading.set(false);
      }
    });
  }

  public createFlow(name: string, steps: FlowStep[]): Promise<boolean> {
    this.error.set(null);
    return new Promise((resolve) => {
      this.http.post<Flow>('/api/flows', { name, steps }).subscribe({
        next: (flow) => {
          this.flows.update((list) => [...list, flow]);
          resolve(true);
        },
        error: (err) => {
          this.error.set(err?.error?.detail || 'Falha ao criar fluxo.');
          resolve(false);
        }
      });
    });
  }

  public updateFlow(id: string, name: string, steps: FlowStep[]): Promise<boolean> {
    this.error.set(null);
    return new Promise((resolve) => {
      this.http.put<Flow>(`/api/flows/${id}`, { name, steps }).subscribe({
        next: (flow) => {
          this.flows.update((list) => list.map((f) => (f.id === id ? flow : f)));
          resolve(true);
        },
        error: (err) => {
          this.error.set(err?.error?.detail || 'Falha ao atualizar fluxo.');
          resolve(false);
        }
      });
    });
  }

  public deleteFlow(id: string): Promise<boolean> {
    return new Promise((resolve) => {
      this.http.delete(`/api/flows/${id}`).subscribe({
        next: () => {
          this.flows.update((list) => list.filter((f) => f.id !== id));
          resolve(true);
        },
        error: () => resolve(false)
      });
    });
  }

  /** Builds the goal text sent to the agent for a flow, from its ordered steps. */
  public buildFlowGoal(flow: Flow): string {
    if (!flow.steps.length) return flow.name;
    const stepLines = flow.steps.map(
      (s) => `${s.step_no}. ${s.action}${s.expected_result ? ` (Esperado: ${s.expected_result})` : ''}`
    );
    return `${flow.name}\n\n${stepLines.join('\n')}`;
  }
}
