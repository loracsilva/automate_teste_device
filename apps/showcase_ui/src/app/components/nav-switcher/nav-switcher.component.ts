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

import { Component, ChangeDetectionStrategy, inject, signal } from '@angular/core';

import { RouterLink, RouterLinkActive } from '@angular/router';
import { AdoImportStateService } from '../../services/ado-import-state.service';

@Component({
  selector: 'app-nav-switcher',
  standalone: true,
  imports: [RouterLink, RouterLinkActive],
  template: `
    <header class="app-header" aria-label="Cabeçalho">
      <a routerLink="/" class="brand" title="Artemis QA">
        <!-- Troca pela logo oficial da Accenture assim que o arquivo for
             adicionado em public/ (ex.: public/client-logo.svg). Até lá,
             cai no wordmark abaixo. -->
        @if (clientLogoFound()) {
          <img src="/client-logo.svg" alt="Accenture" class="brand-client-logo" (error)="clientLogoFound.set(false)" />
          <span class="brand-divider"></span>
        }
        <span class="brand-wordmark">Artemis <span class="brand-wordmark-accent">QA</span></span>
      </a>

      <nav class="app-nav" aria-label="Navegação principal">
        <a
          routerLink="/"
          routerLinkActive="active"
          [routerLinkActiveOptions]="{exact: true}"
          class="nav-tab-btn"
          title="Início: tarefa rápida no modo Flash"
        >
          <span class="material-symbols-outlined tab-icon">bolt</span>
          <span class="tab-label">Início</span>
        </a>
        <a
          routerLink="/tarefa"
          routerLinkActive="active"
          class="nav-tab-btn"
          title="Tarefa: compor e acompanhar a execução no celular"
        >
          <span class="material-symbols-outlined tab-icon">space_dashboard</span>
          <span class="tab-label">Tarefa</span>
        </a>
        <a
          routerLink="/resultados"
          routerLinkActive="active"
          class="nav-tab-btn"
          title="Ver resultados e evidências dos testes"
        >
          <span class="material-symbols-outlined tab-icon">fact_check</span>
          <span class="tab-label">Resultados</span>
        </a>
        @if (adoState.hasData()) {
          <a
            routerLink="/casos-de-teste"
            routerLinkActive="active"
            class="nav-tab-btn"
            title="Casos de Teste: selecionar e executar os casos importados do ADO"
          >
            <span class="material-symbols-outlined tab-icon">checklist</span>
            <span class="tab-label">Casos de Teste</span>
          </a>
        }
        <a
          routerLink="/fluxos"
          routerLinkActive="active"
          class="nav-tab-btn"
          title="Fluxos reutilizáveis (ex.: Abrir o app)"
        >
          <span class="material-symbols-outlined tab-icon">account_tree</span>
          <span class="tab-label">Fluxos</span>
        </a>
        <a
          routerLink="/organograma"
          routerLinkActive="active"
          class="nav-tab-btn"
          title="Organograma: definir a ordem de execução arrastando fluxos e testes"
        >
          <span class="material-symbols-outlined tab-icon">schema</span>
          <span class="tab-label">Organograma</span>
        </a>
      </nav>

      <div class="app-header-actions">
        <a
          routerLink="/importacao-ado"
          routerLinkActive="active"
          class="header-icon-btn"
          title="Importar casos de teste do ADO"
          aria-label="Importar ADO"
        >
          <span class="material-symbols-outlined">{{ adoState.hasData() ? 'checklist' : 'upload_file' }}</span>
        </a>
        <a
          routerLink="/configuracao"
          routerLinkActive="active"
          class="header-icon-btn settings-gear-btn"
          title="Configuração do Sistema & Pré-requisitos"
          aria-label="Abrir Configuração"
        >
          <span class="material-symbols-outlined">settings</span>
        </a>
      </div>
    </header>
  `,
  changeDetection: ChangeDetectionStrategy.Eager,
  styleUrls: ['./nav-switcher.component.scss']
})
export class NavSwitcherComponent {
  public adoState = inject(AdoImportStateService);
  protected clientLogoFound = signal(true);
}
