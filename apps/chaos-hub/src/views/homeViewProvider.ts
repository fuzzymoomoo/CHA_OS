import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { CaptureItem, MemoryHealth, MemoryHit, NextActionResult, TaskItem } from '../models/types';
import { log } from '../utils/logging';

export class HomeViewProvider implements vscode.WebviewViewProvider {
  private view: vscode.WebviewView | undefined;

  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly brainClient: AiRouterClient,
    private readonly extensionUri: vscode.Uri,
  ) {}

  async resolveWebviewView(view: vscode.WebviewView): Promise<void> {
    this.view = view;
    view.webview.options = {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, 'media')],
    };
    view.webview.onDidReceiveMessage(async (message: { type: string; captureId?: string; taskId?: string }) => {
      try {
        switch (message.type) {
          case 'refresh':
            await this.refresh();
            break;
          case 'quickCapture':
            await vscode.commands.executeCommand('chaos.quickCapture');
            await this.refresh();
            break;
          case 'dailyReview':
            await vscode.commands.executeCommand('chaos.runDailyReview');
            await this.refresh();
            break;
          case 'openChronos':
            await vscode.commands.executeCommand('chaos.openChronos');
            break;
          case 'openInboxReview':
            await vscode.commands.executeCommand('chaos.openInboxReview', message.captureId);
            break;
          case 'openTaskWorkbench':
            await vscode.commands.executeCommand('chaos.openTaskWorkbench', message.taskId);
            break;
        }
      } catch (error) {
        const detail = error instanceof Error ? error.message : String(error);
        await vscode.window.showErrorMessage(`CHA_OS Home action failed: ${detail}`);
      }
    });
    try {
      await this.refresh();
    } catch (error) {
      log(`CHA_OS Home initial render failed: ${formatError(error)}`);
      this.view.webview.html = this.getHtml({
        logoUri: this.view.webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png')).toString(),
        summary: { inboxCount: 0, taskCount: 0, shoppingCount: 0, recentCapturePreview: null },
        tasks: [],
        captures: [],
        shoppingCount: 0,
        nextAction: null,
        memoryHealth: null,
        wakeUpHits: [],
        serviceWarning: `CHA_OS Home could not load yet. ${formatError(error)}`,
      });
    }
  }

  async refresh(): Promise<void> {
    if (!this.view) {
      return;
    }

    let serviceWarning: string | null = null;
    let summary = { inboxCount: 0, taskCount: 0, shoppingCount: 0, recentCapturePreview: null as string | null };
    let captures: CaptureItem[] = [];
    let tasks: TaskItem[] = [];
    let shopping: Array<{ checked: boolean }> = [];

    try {
      [summary, captures, tasks, shopping] = await Promise.all([
        this.captureClient.getDashboard(),
        this.captureClient.listCaptures(5).catch(() => [] as CaptureItem[]),
        this.captureClient.listTasks().catch(() => [] as TaskItem[]),
        this.captureClient.listShoppingItems().catch(() => []),
      ]);
    } catch (error) {
      serviceWarning = `Capture service unavailable. ${formatError(error)}`;
      log(`CHA_OS Home capture refresh failed: ${formatError(error)}`);
    }

    let nextAction: NextActionResult | null = null;
    let memoryHealth: MemoryHealth | null = null;
    let wakeUpHits: MemoryHit[] = [];

    try {
      nextAction = await this.brainClient.getNextAction(tasks.filter(t => t.status !== 'done').map(t => t.title));
    } catch {
      nextAction = null;
    }

    try {
      memoryHealth = await this.brainClient.getMemoryHealth();
      if (memoryHealth.ok) {
        wakeUpHits = await this.brainClient.wakeUpMemory({
          topic: 'chaos home',
          seeds: [
            ...tasks.slice(0, 3).map(t => t.title),
            ...captures.slice(0, 2).map(c => c.aiSummary || c.transcript || c.rawContent),
          ],
          limit: 4,
        });
      }
    } catch {
      memoryHealth = null;
    }

    const logoUri = this.view.webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png'));
    this.view.webview.html = this.getHtml({
      logoUri: logoUri.toString(),
      summary,
      tasks: tasks.slice(0, 5),
      captures,
      shoppingCount: shopping.filter(item => !item.checked).length,
      nextAction,
      memoryHealth,
      wakeUpHits,
      serviceWarning,
    });
  }

  private getHtml(data: {
    logoUri: string;
    summary: { inboxCount: number; taskCount: number; shoppingCount: number; recentCapturePreview: string | null };
    tasks: TaskItem[];
    captures: CaptureItem[];
    shoppingCount: number;
    nextAction: NextActionResult | null;
    memoryHealth: MemoryHealth | null;
    wakeUpHits: MemoryHit[];
    serviceWarning: string | null;
  }): string {
    const taskRows = data.tasks.length > 0
      ? data.tasks.map(task => `
          <button class="list-row" data-action="openTaskWorkbench" data-task-id="${task.id}">
            <div class="row-title">${escapeHtml(task.title)}</div>
            <div class="row-meta">${escapeHtml(task.dueHint || task.status)}</div>
          </button>
        `).join('')
      : `<div class="empty">No open tasks yet.</div>`;

    const captureRows = data.captures.length > 0
      ? data.captures.map(capture => `
          <button class="list-row" data-action="openInboxReview" data-capture-id="${capture.id}">
            <div class="row-title">${escapeHtml(shortText(capture.aiSummary || capture.transcript || capture.rawContent, 80))}</div>
            <div class="row-meta">${escapeHtml(capture.aiType || capture.status)}</div>
          </button>
        `).join('')
      : `<div class="empty">Inbox is quiet right now.</div>`;

    const wakeUp = data.wakeUpHits.length > 0
      ? data.wakeUpHits.map(hit => `
          <div class="memory-item">
            <div class="memory-head">${escapeHtml(hit.room)} | ${escapeHtml(hit.source)}</div>
            <div class="memory-excerpt">${escapeHtml(shortText(hit.excerpt, 180))}</div>
          </div>
        `).join('')
      : `<div class="empty">${memoryEmptyText(data.memoryHealth)}</div>`;

    const serviceWarning = data.serviceWarning
      ? `<div class="warning">${escapeHtml(data.serviceWarning)}</div>`
      : '';

    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body { margin: 0; padding: 14px; font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-sideBar-background); }
    .header { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; }
    .header img { height: 34px; }
    .title { font-size: 1.1em; font-weight: 700; }
    .subtitle { color: var(--vscode-descriptionForeground); font-size: 0.88em; }
    .actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-bottom: 14px; }
    .action-btn, .list-row {
      border: 1px solid var(--vscode-panel-border);
      background: var(--vscode-editorWidget-background);
      color: var(--vscode-foreground);
      border-radius: 8px;
      cursor: pointer;
    }
    .action-btn { padding: 10px 12px; text-align: left; }
    .action-btn:hover, .list-row:hover { border-color: var(--vscode-focusBorder); }
    .metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-bottom: 14px; }
    .metric { background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-panel-border); border-radius: 10px; padding: 10px; }
    .metric-value { font-size: 1.2em; font-weight: 700; }
    .metric-label { color: var(--vscode-descriptionForeground); font-size: 0.82em; }
    .panel { background: var(--vscode-editorWidget-background); border: 1px solid var(--vscode-panel-border); border-radius: 10px; padding: 12px; margin-bottom: 12px; }
    .panel h3 { margin: 0 0 8px; font-size: 0.96em; }
    .next-action { font-weight: 600; margin-bottom: 6px; }
    .reason { color: var(--vscode-descriptionForeground); font-size: 0.85em; }
    .list-row { width: 100%; text-align: left; padding: 10px; margin-bottom: 8px; }
    .row-title { font-size: 0.9em; margin-bottom: 4px; }
    .row-meta { color: var(--vscode-descriptionForeground); font-size: 0.8em; }
    .memory-item { border-top: 1px solid var(--vscode-panel-border); padding-top: 8px; margin-top: 8px; }
    .memory-item:first-child { border-top: none; padding-top: 0; margin-top: 0; }
    .memory-head { font-size: 0.8em; color: var(--vscode-descriptionForeground); margin-bottom: 4px; }
    .memory-excerpt { font-size: 0.88em; }
    .empty { color: var(--vscode-descriptionForeground); font-size: 0.85em; }
    .warning {
      background: var(--vscode-inputValidation-warningBackground);
      border: 1px solid var(--vscode-inputValidation-warningBorder);
      color: var(--vscode-inputValidation-warningForeground);
      border-radius: 10px;
      padding: 10px 12px;
      margin-bottom: 12px;
      font-size: 0.85em;
    }
  </style>
</head>
<body>
  <div class="header">
    <img src="${data.logoUri}" alt="CHA_OS">
    <div>
      <div class="title">CHA_OS Home</div>
      <div class="subtitle">Cognitive cockpit, not just a pile of lists.</div>
    </div>
  </div>

  ${serviceWarning}

  <div class="actions">
    <button class="action-btn" data-action="quickCapture">Quick Capture</button>
    <button class="action-btn" data-action="dailyReview">Daily Review</button>
    <button class="action-btn" data-action="openChronos">Open Chronos</button>
    <button class="action-btn" data-action="refresh">Refresh</button>
  </div>

  <div class="metrics">
    <div class="metric"><div class="metric-value">${data.summary.inboxCount}</div><div class="metric-label">Inbox</div></div>
    <div class="metric"><div class="metric-value">${data.summary.taskCount}</div><div class="metric-label">Tasks</div></div>
    <div class="metric"><div class="metric-value">${data.shoppingCount}</div><div class="metric-label">Shopping</div></div>
  </div>

  <div class="panel">
    <h3>Next Action</h3>
    <div class="next-action">${escapeHtml(data.nextAction?.nextAction || 'Nothing urgent right now.')}</div>
    <div class="reason">${escapeHtml(data.nextAction?.reason || 'Capture something or take a breath.')}</div>
  </div>

  <div class="panel">
    <h3>Recent Tasks</h3>
    ${taskRows}
  </div>

  <div class="panel">
    <h3>Inbox Review</h3>
    ${captureRows}
  </div>

  <div class="panel">
    <h3>Shared Memory</h3>
    ${wakeUp}
  </div>

  <script>
    const vscode = acquireVsCodeApi();
    document.querySelectorAll('[data-action]').forEach((el) => {
      el.addEventListener('click', () => {
        vscode.postMessage({
          type: el.getAttribute('data-action'),
          captureId: el.getAttribute('data-capture-id') || undefined,
          taskId: el.getAttribute('data-task-id') || undefined,
        });
      });
    });
  </script>
</body>
</html>`;
  }
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function shortText(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 3)}...` : value;
}

function memoryEmptyText(health: MemoryHealth | null): string {
  if (!health) {
    return 'Memory status is unavailable.';
  }
  if (!health.enabled) {
    return 'MemPalace is disabled for this workspace.';
  }
  if (!health.ok) {
    return health.warning || 'MemPalace is unavailable.';
  }
  return 'No relevant shared memory surfaced yet.';
}

function formatError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
