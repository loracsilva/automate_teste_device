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

import { Component, ChangeDetectionStrategy, OnInit, inject, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { FlowLibraryService, FlowStep } from '../../services/flow-library.service';

interface DraftStep extends FlowStep {
  localId: number;
}

@Component({
  selector: 'app-flows',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './flows.component.html',
  styleUrls: ['./flows.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class FlowsComponent implements OnInit {
  public state = inject(FlowLibraryService);

  public editingId = signal<string | null>(null);
  public isCreatingNew = signal<boolean>(false);
  public draftName = signal<string>('');
  public draftSteps = signal<DraftStep[]>([]);
  public isSaving = signal<boolean>(false);
  private nextLocalId = 1;

  public isEditorOpen = () => this.isCreatingNew() || this.editingId() !== null;

  ngOnInit(): void {
    this.state.fetchFlows();
  }

  public startNew(): void {
    this.isCreatingNew.set(true);
    this.editingId.set(null);
    this.draftName.set('');
    this.draftSteps.set([{ localId: this.nextLocalId++, step_no: 1, action: '', expected_result: '' }]);
  }

  public startEdit(flowId: string): void {
    const flow = this.state.flows().find((f) => f.id === flowId);
    if (!flow) return;
    this.isCreatingNew.set(false);
    this.editingId.set(flowId);
    this.draftName.set(flow.name);
    this.draftSteps.set(flow.steps.map((s) => ({ ...s, localId: this.nextLocalId++ })));
  }

  public cancelEdit(): void {
    this.isCreatingNew.set(false);
    this.editingId.set(null);
  }

  public addStep(): void {
    this.draftSteps.update((steps) => [
      ...steps,
      { localId: this.nextLocalId++, step_no: steps.length + 1, action: '', expected_result: '' }
    ]);
  }

  public removeStep(localId: number): void {
    this.draftSteps.update((steps) =>
      steps.filter((s) => s.localId !== localId).map((s, idx) => ({ ...s, step_no: idx + 1 }))
    );
  }

  public async save(): Promise<void> {
    const name = this.draftName().trim();
    if (!name) return;
    const steps: FlowStep[] = this.draftSteps()
      .filter((s) => s.action.trim())
      .map((s, idx) => ({ step_no: idx + 1, action: s.action.trim(), expected_result: s.expected_result?.trim() || null }));

    this.isSaving.set(true);
    const ok = this.editingId()
      ? await this.state.updateFlow(this.editingId()!, name, steps)
      : await this.state.createFlow(name, steps);
    this.isSaving.set(false);
    if (ok) {
      this.cancelEdit();
    }
  }

  public async deleteFlow(flowId: string): Promise<void> {
    await this.state.deleteFlow(flowId);
    if (this.editingId() === flowId) {
      this.cancelEdit();
    }
  }
}
