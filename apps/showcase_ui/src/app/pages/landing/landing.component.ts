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

import { Component, ChangeDetectionStrategy, OnInit, ViewChild, ElementRef, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { AgentService } from '../../services/agent.service';
import { SystemService } from '../../services/system.service';

/** Google-homepage-style landing screen: the only thing that matters is the
 * Flash task input, front and center, with a couple of lines of basic usage
 * instructions underneath. */
@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [FormsModule, RouterLink],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class LandingComponent implements OnInit {
  private agentService = inject(AgentService);
  private router = inject(Router);
  public system = inject(SystemService);

  public taskInput = signal<string>('');
  public isSubmitting = signal<boolean>(false);
  public errorMessage = signal<string | null>(null);

  // Automation target: 'android' (app) or 'web' (site), picked right here
  // before typing the goal. Pre-filled from the default set in Configurações.
  public targetPlatform = signal<'android' | 'web'>('android');
  private targetUrlSignal = signal<string>('');
  public get targetUrl(): string { return this.targetUrlSignal(); }
  public set targetUrl(value: string) { this.targetUrlSignal.set(value); }
  private targetPackageSignal = signal<string>('');
  public get targetPackage(): string { return this.targetPackageSignal(); }
  public set targetPackage(value: string) { this.targetPackageSignal.set(value); }

  ngOnInit(): void {
    if (typeof localStorage === 'undefined') return;
    const platform = localStorage.getItem('artemis_default_target_platform');
    if (platform === 'android' || platform === 'web') {
      this.targetPlatform.set(platform);
    }
    this.targetPackageSignal.set(localStorage.getItem('artemis_default_target_package') || '');
    this.targetUrlSignal.set(localStorage.getItem('artemis_default_target_url') || '');
  }

  public setTargetPlatform(platform: 'android' | 'web'): void {
    this.targetPlatform.set(platform);
  }

  @ViewChild('landingInput') public inputRef?: ElementRef<HTMLTextAreaElement>;

  public onKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.submitTask();
    }
  }

  // Shown when the task is submitted with no target parameters registered
  // yet (no package name, no URL), so the user picks App x Site explicitly
  // instead of silently running against whatever platform happens to be
  // toggled.
  public showTargetPrompt = signal<boolean>(false);

  public submitTask(): void {
    const goal = this.taskInput().trim();
    if (!goal || this.isSubmitting()) return;
    if (!this.targetUrl.trim() && !this.targetPackage.trim()) {
      this.showTargetPrompt.set(true);
      return;
    }
    this.performSubmit();
  }

  public resolveTargetPrompt(platform: 'android' | 'web'): void {
    this.targetPlatform.set(platform);
    this.showTargetPrompt.set(false);
    this.performSubmit();
  }

  public cancelTargetPrompt(): void {
    this.showTargetPrompt.set(false);
  }

  private performSubmit(): void {
    const goal = this.taskInput().trim();
    const isWeb = this.targetPlatform() === 'web';
    const url = this.targetUrl.trim();
    const packageName = this.targetPackage.trim();
    if (isWeb && !url) {
      this.errorMessage.set('Informe a URL do site antes de iniciar a tarefa.');
      setTimeout(() => this.errorMessage.set(null), 4000);
      return;
    }

    this.isSubmitting.set(true);
    this.errorMessage.set(null);

    // A web target has no installed app to open: fold the starting URL into
    // the goal itself so the agent's first action is navigating there.
    const effectiveGoal = isWeb ? `Acesse ${url} e então: ${goal}` : goal;
    const target = isWeb
      ? ({ platform: 'web', url } as const)
      : packageName
        ? ({ platform: 'android', packageName } as const)
        : undefined;

    this.agentService.runTask(effectiveGoal, 'flash', undefined, undefined, undefined, target).subscribe({
      next: () => {
        this.isSubmitting.set(false);
        this.taskInput.set('');
        this.router.navigateByUrl('/tarefa');
      },
      error: (err) => {
        this.isSubmitting.set(false);
        this.errorMessage.set(err?.error?.detail || 'O executor está ocupado. Aguarde a tarefa atual terminar.');
        setTimeout(() => this.errorMessage.set(null), 5000);
      }
    });
  }
}
