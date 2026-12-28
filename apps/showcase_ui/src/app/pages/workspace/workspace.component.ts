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

import { Component, ChangeDetectionStrategy, NgZone, DestroyRef, inject, computed, signal, ViewChild, ElementRef, OnInit } from '@angular/core';

import { FormsModule } from '@angular/forms';
import { AgentStreamComponent } from '../../components/agent-stream/agent-stream.component';
import { ChatInterfaceComponent } from '../../components/chat-interface/chat-interface.component';
import { FloatingVideoPlayerComponent } from '../../components/floating-video-player/floating-video-player.component';
import { AgentService } from '../../services/agent.service';

@Component({
  selector: 'app-workspace',
  standalone: true,
  imports: [
    FormsModule,
    AgentStreamComponent,
    ChatInterfaceComponent,
    FloatingVideoPlayerComponent
],
  templateUrl: './workspace.component.html',
  styleUrl: './workspace.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush
})
export class WorkspaceComponent implements OnInit {
  public agentService = inject(AgentService);
  private zone = inject(NgZone);
  private destroyRef = inject(DestroyRef);

  // Default right panel width to 1/3 of the screen (or 450px as fallback)
  public rightPanelWidth = signal<number>(
    typeof window !== 'undefined' ? Math.round(window.innerWidth / 3) : 450
  );
  public isDragging = signal<boolean>(false);
  private dragWidthRafId: number | null = null;
  private pendingDragWidth = 0;

  // Floating Command Bar State. taskInput is backed by a signal so computed
  // expressions (isBarExpanded) genuinely track it under OnPush.
  private taskInputSignal = signal<string>('');
  public get taskInput(): string { return this.taskInputSignal(); }
  public set taskInput(value: string) { this.taskInputSignal.set(value); }
  public isSubmitting = signal<boolean>(false);
  public errorMessage = signal<string | null>(null);
  public selectedProfile = signal<'flash' | 'pro'>('flash');

  // Automation target: 'android' (an app on the connected device, via ADB) or
  // 'web' (a site via Playwright, navigating to targetUrl before the task's
  // own goal). Chosen up front, right in the task composer.
  public targetPlatform = signal<'android' | 'web'>('android');
  private targetUrlSignal = signal<string>('');
  public get targetUrl(): string { return this.targetUrlSignal(); }
  public set targetUrl(value: string) { this.targetUrlSignal.set(value); }
  // Optional: lock the app target to a specific package (otherwise whatever
  // app is already open/foreground on the device is used).
  private targetPackageSignal = signal<string>('');
  public get targetPackage(): string { return this.targetPackageSignal(); }
  public set targetPackage(value: string) { this.targetPackageSignal.set(value); }

  // Expand States (Signals for 0-latency reactivity)
  public isHoveringCard = signal<boolean>(false);
  public isInputFocused = signal<boolean>(false);

  @ViewChild('dockInput') public dockInputRef?: ElementRef<HTMLTextAreaElement>;

  ngOnInit(): void {
    if (typeof localStorage !== 'undefined') {
      const saved = localStorage.getItem('artemis_selected_profile');
      if (saved === 'flash' || saved === 'pro') {
        this.selectedProfile.set(saved);
      }

      // Pre-fill the target toggle from the default set in Configurações.
      const platform = localStorage.getItem('artemis_default_target_platform');
      if (platform === 'android' || platform === 'web') {
        this.targetPlatform.set(platform);
      }
      this.targetPackageSignal.set(localStorage.getItem('artemis_default_target_package') || '');
      this.targetUrlSignal.set(localStorage.getItem('artemis_default_target_url') || '');
    }

    // The global ⌘K/Ctrl+K shortcut is registered outside the Angular zone so
    // ordinary typing never schedules an extra change-detection pass.
    this.zone.runOutsideAngular(() => {
      window.addEventListener('keydown', this.onGlobalKeyDown);
    });
    this.destroyRef.onDestroy(() => {
      window.removeEventListener('keydown', this.onGlobalKeyDown);
      this.detachDragListeners();
    });
  }

  /**
   * Set agent architecture profile ('flash' vs 'pro')
   */
  public setProfile(profile: 'flash' | 'pro', event?: MouseEvent): void {
    if (event) {
      event.stopPropagation();
    }
    this.selectedProfile.set(profile);
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('artemis_selected_profile', profile);
    }
  }

  /**
   * Switch the automation target between the local Android device and a web
   * browser (Playwright). Resets the URL field when leaving 'web'.
   */
  public setTargetPlatform(platform: 'android' | 'web', event?: MouseEvent): void {
    if (event) {
      event.stopPropagation();
    }
    this.targetPlatform.set(platform);
    if (platform === 'android') {
      this.targetUrl = '';
    } else {
      this.targetPackage = '';
    }
  }

  /**
   * Computed boolean whether the currently viewed task is actively running or paused.
   * Only displays the stop/cancel button when inspecting an active task.
   */
  public isTaskRunning = computed(() => {
    return this.agentService.isCurrentSessionRunning();
  });

  /**
   * Dynamic tooltip and label indicating which task will be stopped
   */
  public stopButtonTitle = computed(() => {
    const session = this.agentService.currentSession();
    if (session?.initial_goal) {
      const truncated = session.initial_goal.length > 45
        ? session.initial_goal.substring(0, 42) + '...'
        : session.initial_goal;
      return `Parar tarefa atual: "${truncated}"`;
    }
    const curId = this.agentService.currentSessionId();
    if (curId) {
      return `Parar tarefa atual (${curId})`;
    }
    return 'Parar tarefa em execução';
  });

  /**
   * Computed boolean whether the command bar should be in its expanded state:
   * - Mouse is hovering directly on the command card
   * - Input textarea is focused
   * - User has entered task text (drafting)
   */
  public isBarExpanded = computed(() => {
    return (
      this.isHoveringCard() ||
      this.isInputFocused() ||
      this.taskInput.trim().length > 0
    );
  });

  /**
   * Focus input handler
   */
  public onInputFocus(): void {
    this.isInputFocused.set(true);
  }

  /**
   * Blur input handler
   */
  public onInputBlur(): void {
    this.isInputFocused.set(false);
  }

  /**
   * Click on the resting capsule or dock card to focus textarea
   */
  public onCardClick(event: MouseEvent): void {
    const target = event.target as HTMLElement;
    // Don't steal focus if clicking action buttons or textarea directly
    if (target.closest('button') || target.tagName.toLowerCase() === 'textarea') {
      return;
    }
    this.focusInput();
  }

  /**
   * Focus textarea programmatically
   */
  public focusInput(): void {
    setTimeout(() => {
      this.dockInputRef?.nativeElement?.focus();
    }, 30);
  }

  /**
   * Clear typed task input
   */
  public clearInput(event?: MouseEvent): void {
    if (event) {
      event.stopPropagation();
    }
    this.taskInput = '';
    if (this.dockInputRef?.nativeElement) {
      this.dockInputRef.nativeElement.style.height = 'auto';
      this.dockInputRef.nativeElement.focus();
    }
  }

  /**
   * Auto-resize textarea as user types multi-line tasks
   */
  public onTextareaInput(event: Event): void {
    const textarea = event.target as HTMLTextAreaElement;
    if (!textarea) return;
    textarea.style.height = 'auto';
    const newHeight = Math.min(Math.max(textarea.scrollHeight, 24), 120);
    textarea.style.height = `${newHeight}px`;
  }

  /**
   * Global keyboard shortcut (⌘K or Ctrl+K) to focus input bar from anywhere
   */
  private onGlobalKeyDown = (event: KeyboardEvent): void => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      this.focusInput();
    }
  };

  /**
   * Handle enter key in floating dock textarea
   */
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

  /**
   * Submit a new task instruction
   */
  public submitTask(): void {
    const goal = this.taskInput.trim();
    if (!goal || this.isSubmitting()) {
      return;
    }
    if (!this.targetUrl.trim() && !this.targetPackage.trim()) {
      this.showTargetPrompt.set(true);
      return;
    }
    this.performSubmit();
  }

  /**
   * Resolve the "no target configured" prompt: lock in the chosen platform
   * and proceed with submission.
   */
  public resolveTargetPrompt(platform: 'android' | 'web'): void {
    this.targetPlatform.set(platform);
    this.showTargetPrompt.set(false);
    this.performSubmit();
  }

  public cancelTargetPrompt(): void {
    this.showTargetPrompt.set(false);
  }

  private performSubmit(): void {
    const goal = this.taskInput.trim();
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

    if (this.dockInputRef?.nativeElement) {
      this.dockInputRef.nativeElement.blur();
    }
    this.isInputFocused.set(false);

    // A web target has no installed app to open: fold the starting URL into
    // the goal itself so the agent's first action is navigating there.
    const effectiveGoal = isWeb ? `Acesse ${url} e então: ${goal}` : goal;
    const target = isWeb
      ? ({ platform: 'web', url } as const)
      : packageName
        ? ({ platform: 'android', packageName } as const)
        : undefined;

    this.agentService
      .runTask(effectiveGoal, this.selectedProfile(), undefined, undefined, undefined, target)
      .subscribe({
      next: (res) => {
        this.taskInput = '';
        if (this.dockInputRef?.nativeElement) {
          this.dockInputRef.nativeElement.style.height = 'auto';
        }
        this.isSubmitting.set(false);
        this.agentService.fetchStatus();
      },
      error: (err) => {
        console.error('Failed to submit task:', err);
        this.isSubmitting.set(false);
        this.errorMessage.set(err.error?.detail || 'O executor está ocupado. Aguarde a tarefa atual terminar.');
        setTimeout(() => {
          this.errorMessage.set(null);
        }, 5000);
      }
    });
  }

  /**
   * Stop currently viewed task
   */
  public stopTask(event?: MouseEvent): void {
    if (event) {
      event.stopPropagation();
    }
    if (!this.isTaskRunning()) {
      return;
    }
    const targetSessionId = this.agentService.currentSessionId();
    this.isSubmitting.set(true);
    this.errorMessage.set(null);
    this.agentService.stopTask(targetSessionId, false);
    setTimeout(() => {
      this.isSubmitting.set(false);
    }, 400);
  }

  /**
   * Handle mouse down on resizer bar to start dragging. The move/up listeners
   * are attached only for the duration of the drag and run outside the Angular
   * zone: idle mouse movement over the workspace never triggers change
   * detection, and drag updates are coalesced to one per animation frame.
   */
  public onDragStart(event: MouseEvent): void {
    this.isDragging.set(true);
    event.preventDefault();
    this.zone.runOutsideAngular(() => {
      document.addEventListener('mousemove', this.onMouseMove);
      document.addEventListener('mouseup', this.onMouseUp);
    });
  }

  private onMouseMove = (event: MouseEvent): void => {
    if (!this.isDragging()) {
      return;
    }

    const newWidth = window.innerWidth - event.clientX;
    const minWidth = 250;
    const maxWidth = window.innerWidth - 300;

    // Apply boundary limits to prevent panels from shrinking too much
    if (newWidth >= minWidth && newWidth <= maxWidth) {
      this.pendingDragWidth = newWidth;
      if (this.dragWidthRafId === null) {
        this.dragWidthRafId = requestAnimationFrame(() => {
          this.dragWidthRafId = null;
          this.rightPanelWidth.set(this.pendingDragWidth);
        });
      }
    }
  };

  private onMouseUp = (): void => {
    this.isDragging.set(false);
    this.detachDragListeners();
  };

  private detachDragListeners(): void {
    document.removeEventListener('mousemove', this.onMouseMove);
    document.removeEventListener('mouseup', this.onMouseUp);
    if (this.dragWidthRafId !== null) {
      cancelAnimationFrame(this.dragWidthRafId);
      this.dragWidthRafId = null;
    }
  }
}
