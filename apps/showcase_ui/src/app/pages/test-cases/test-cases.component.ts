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

import { Component, ChangeDetectionStrategy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { AdoImportStateService } from '../../services/ado-import-state.service';

/**
 * CRUD screen for imported ADO test cases: cards of everything imported so
 * far (importing another spreadsheet adds onto this, never replaces it),
 * with delete per case/plan, and optional selection to execute individually
 * or in group -- running them is not required to use this screen.
 */
@Component({
  selector: 'app-test-cases',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './test-cases.component.html',
  styleUrls: ['./test-cases.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class TestCasesComponent {
  public state = inject(AdoImportStateService);

  public onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.state.parseFile(file);
    input.value = '';
  }

  public deleteGroup(usKey: string, usTitle: string): void {
    if (!confirm(`Remover o plano "${usTitle}" e todos os seus casos?`)) return;
    this.state.deleteGroup(usKey);
  }

  public deleteCase(caseId: string, caseTitle: string): void {
    if (!confirm(`Remover o caso "${caseTitle}"?`)) return;
    this.state.deleteCase(caseId);
  }
}
