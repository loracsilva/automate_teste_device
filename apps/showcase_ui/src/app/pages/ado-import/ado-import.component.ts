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
import { Router } from '@angular/router';

import { AdoImportStateService } from '../../services/ado-import-state.service';

@Component({
  selector: 'app-ado-import',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './ado-import.component.html',
  styleUrls: ['./ado-import.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class AdoImportComponent {
  public state = inject(AdoImportStateService);
  private router = inject(Router);

  public onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.state.parseFile(file);
    input.value = '';
  }

  public goToWorkspace(): void {
    this.router.navigate(['/tarefa']);
  }

  public goToTestCases(): void {
    this.router.navigate(['/casos-de-teste']);
  }
}
