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

import { Routes } from '@angular/router';
import { HomeComponent } from './pages/home/home.component';
import { WorkspaceComponent } from './pages/workspace/workspace.component';
import { LegacyWorkspaceComponent } from './pages/legacy-workspace/legacy-workspace.component';
import { ResultsComponent } from './pages/results/results.component';
import { AdoImportComponent } from './pages/ado-import/ado-import.component';
import { TestCasesComponent } from './pages/test-cases/test-cases.component';
import { FlowsComponent } from './pages/flows/flows.component';
import { OrgChartComponent } from './pages/org-chart/org-chart.component';
import { LandingComponent } from './pages/landing/landing.component';

export const routes: Routes = [
  { path: '', component: LandingComponent },
  { path: 'tarefa', component: WorkspaceComponent },
  { path: 'workspace', redirectTo: 'tarefa', pathMatch: 'full' },
  { path: 'configuracao', component: HomeComponent },
  { path: 'check', component: LegacyWorkspaceComponent },
  { path: 'resultados', component: ResultsComponent },
  { path: 'importacao-ado', component: AdoImportComponent },
  { path: 'casos-de-teste', component: TestCasesComponent },
  { path: 'fluxos', component: FlowsComponent },
  { path: 'organograma', component: OrgChartComponent },
  { path: '**', redirectTo: '' }
];
