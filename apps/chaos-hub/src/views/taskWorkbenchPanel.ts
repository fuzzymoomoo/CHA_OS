import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { CaptureItem, MemoryHit, NoteItem, ShoppingItem, TaskItem } from '../models/types';

export class TaskWorkbenchPanel {
  private panel: vscode.WebviewPanel | undefined;
  private currentTaskId: string | undefined;

  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly brainClient: AiRouterClient,
  ) {}

  async show(taskId?: string): Promise<void> {
    const chosenId = taskId ?? await this.pickTaskId();
    if (!chosenId) {
      return;
    }

    this.currentTaskId = chosenId;
    if (!this.panel) {
      this.panel = vscode.window.createWebviewPanel(
        'chaos.taskWorkbench',
        'CHA_OS Task Workbench',
        vscode.ViewColumn.One,
        { enableScripts: true, retainContextWhenHidden: true }
      );
      this.panel.onDidDispose(() => {
        this.panel = undefined;
        this.currentTaskId = undefined;
      });
      this.panel.webview.onDidReceiveMessage(async (message: { type: string; captureId?: string }) => {
        switch (message.type) {
          case 'complete':
            if (this.currentTaskId) {
              await this.captureClient.completeTask(this.currentTaskId);
              await vscode.commands.executeCommand('chaos.refreshAll');
              await this.render(this.currentTaskId);
            }
            break;
          case 'delete':
            if (this.currentTaskId) {
              await this.captureClient.deleteTask(this.currentTaskId);
              await vscode.commands.executeCommand('chaos.refreshAll');
              this.panel?.dispose();
            }
            break;
          case 'refresh':
            if (this.currentTaskId) {
              await this.render(this.currentTaskId);
            }
            break;
          case 'reviewDuplicates':
            if (this.currentTaskId) {
              await vscode.commands.executeCommand('chaos.reviewTaskDuplicates', this.currentTaskId);
              await this.render(this.currentTaskId);
            }
            break;
          case 'openSourceCapture':
            await vscode.commands.executeCommand('chaos.openInboxReview', message.captureId);
            break;
        }
      });
    } else {
      this.panel.reveal();
    }

    await this.render(chosenId);
  }

  private async pickTaskId(): Promise<string | undefined> {
    const tasks = await this.captureClient.listTasks();
    const pick = await vscode.window.showQuickPick(
      tasks.map(task => ({
        label: task.title,
        description: task.dueHint || task.status,
        id: task.id,
      })),
      { placeHolder: 'Choose a task to inspect' }
    );
    return pick?.id;
  }

  private async render(taskId: string): Promise<void> {
    if (!this.panel) {
      return;
    }

    const task = await this.captureClient.getTask(taskId);
    const [notes, shopping, tasks] = await Promise.all([
      this.captureClient.listNotes(),
      this.captureClient.listShoppingItems(),
      this.captureClient.listTasks(),
    ]);

    const taskSourceIds = task.sourceCaptureIds || [];
    const sourceCaptureIds = taskSourceIds.length > 0
      ? taskSourceIds
      : task.sourceCaptureId
        ? [task.sourceCaptureId]
        : [];
    const sourceCaptures = (await Promise.all(
      sourceCaptureIds.map(async captureId => {
        try {
          return await this.captureClient.getCapture(captureId);
        } catch {
          return null;
        }
      }),
    )).filter((capture): capture is CaptureItem => capture !== null);

    let relatedMemory: MemoryHit[] = [];
    try {
      relatedMemory = await this.brainClient.getRelatedMemory({
        query: [
          task.title,
          task.notes || '',
          ...sourceCaptures.map(capture => capture.aiSummary || capture.transcript || capture.rawContent),
        ].filter(Boolean).join(' '),
        limit: 5,
      });
    } catch {
      relatedMemory = [];
    }

    const relatedNotes = filterBySources(notes, sourceCaptureIds);
    const relatedShopping = filterBySources(shopping, sourceCaptureIds);
    const siblingTasks = tasks.filter(item =>
      item.id !== task.id && sharesSource(item.sourceCaptureIds || [], sourceCaptureIds),
    );

    this.panel.title = `Task: ${task.title}`;
    this.panel.webview.html = this.getHtml(task, sourceCaptures, relatedNotes, relatedShopping, siblingTasks, relatedMemory);
  }

  private getHtml(
    task: TaskItem,
    sourceCaptures: CaptureItem[],
    relatedNotes: NoteItem[],
    relatedShopping: ShoppingItem[],
    siblingTasks: TaskItem[],
    relatedMemory: MemoryHit[],
  ): string {
    const noteList = renderList(relatedNotes.map(note => `<li><strong>${escapeHtml(note.title)}</strong><br>${escapeHtml(shortText(note.content, 180))}</li>`), 'No related notes.');
    const shoppingList = renderList(relatedShopping.map(item => `<li>${escapeHtml(item.name)}${item.quantity ? ` (${escapeHtml(item.quantity)})` : ''}</li>`), 'No related shopping items.');
    const siblingTaskList = renderList(siblingTasks.map(item => `<li>${escapeHtml(item.title)}</li>`), 'No sibling tasks from the same source capture.');
    const memoryList = renderList(relatedMemory.map(hit => `<li><strong>${escapeHtml(hit.room)} | ${escapeHtml(hit.source)}</strong><br>${escapeHtml(shortText(hit.excerpt, 200))}</li>`), 'No related shared memory found yet.');
    const sourceCaptureBlocks = sourceCaptures.length > 0
      ? sourceCaptures.map(capture => `
          <div class="source-block">
            <div class="source-head">
              <strong>${escapeHtml(shortText(capture.aiSummary || capture.transcript || capture.rawContent, 80))}</strong>
              <button class="secondary source-btn" data-capture-id="${escapeHtml(capture.id)}">Open</button>
            </div>
            <div class="capture">${escapeHtml(capture.transcript || capture.rawContent)}</div>
          </div>
        `).join('')
      : '<div class="empty">No source captures linked.</div>';
    const taskSourceIds = task.sourceCaptureIds || [];
    const provenance = taskSourceIds.length > 0 ? `${taskSourceIds.length} linked source capture(s)` : 'No linked source captures';

    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 18px; max-width: 960px; }
    h1 { margin: 0 0 6px; font-size: 1.25em; }
    .meta { color: var(--vscode-descriptionForeground); margin-bottom: 12px; }
    .grid { display: grid; grid-template-columns: 2fr 1fr; gap: 14px; }
    .panel { border: 1px solid var(--vscode-panel-border); background: var(--vscode-editorWidget-background); border-radius: 10px; padding: 14px; margin-bottom: 14px; }
    .panel h3 { margin-top: 0; }
    .notes { white-space: pre-wrap; line-height: 1.5; }
    .capture { white-space: pre-wrap; line-height: 1.5; color: var(--vscode-descriptionForeground); }
    .source-block { border-top: 1px solid var(--vscode-panel-border); padding-top: 10px; margin-top: 10px; }
    .source-block:first-child { border-top: none; padding-top: 0; margin-top: 0; }
    .source-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; }
    ul { margin: 0; padding-left: 18px; }
    li { margin-bottom: 8px; }
    .actions { display: flex; gap: 8px; margin-bottom: 14px; }
    button { padding: 9px 14px; border: none; border-radius: 6px; cursor: pointer; background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
    button.secondary { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
    .empty { color: var(--vscode-descriptionForeground); }
  </style>
</head>
<body>
  <h1>${escapeHtml(task.title)}</h1>
  <div class="meta">Status: ${escapeHtml(task.status)} | Due: ${escapeHtml(task.dueHint || 'none')} | Created: ${escapeHtml(task.createdAt)} | ${escapeHtml(provenance)}</div>

  <div class="actions">
    <button id="complete">Mark Complete</button>
    <button id="reviewDuplicates" class="secondary">Review Duplicate Candidates</button>
    <button id="delete" class="secondary">Delete</button>
    <button id="refresh" class="secondary">Refresh</button>
  </div>

  <div class="grid">
    <div>
      <div class="panel">
        <h3>Task Context</h3>
        <div class="notes">${escapeHtml(task.notes || 'No notes saved for this task yet.')}</div>
      </div>
      <div class="panel">
        <h3>Source Captures</h3>
        ${sourceCaptureBlocks}
      </div>
      <div class="panel">
        <h3>Related Memory</h3>
        ${memoryList}
      </div>
    </div>
    <div>
      <div class="panel">
        <h3>Related Notes</h3>
        ${noteList}
      </div>
      <div class="panel">
        <h3>Related Shopping</h3>
        ${shoppingList}
      </div>
      <div class="panel">
        <h3>Sibling Tasks</h3>
        ${siblingTaskList}
      </div>
    </div>
  </div>

  <script>
    const vscode = acquireVsCodeApi();
    document.getElementById('complete').addEventListener('click', () => vscode.postMessage({ type: 'complete' }));
    document.getElementById('reviewDuplicates').addEventListener('click', () => vscode.postMessage({ type: 'reviewDuplicates' }));
    document.getElementById('delete').addEventListener('click', () => vscode.postMessage({ type: 'delete' }));
    document.getElementById('refresh').addEventListener('click', () => vscode.postMessage({ type: 'refresh' }));
    Array.from(document.querySelectorAll('.source-btn')).forEach((button) => {
      button.addEventListener('click', () => {
        vscode.postMessage({ type: 'openSourceCapture', captureId: button.getAttribute('data-capture-id') });
      });
    });
  </script>
</body>
</html>`;
  }
}

function filterBySources<T extends { sourceCaptureId: string | null }>(items: T[], sourceCaptureIds: string[]): T[] {
  if (sourceCaptureIds.length === 0) {
    return [];
  }
  const sourceSet = new Set(sourceCaptureIds);
  return items.filter(item => item.sourceCaptureId ? sourceSet.has(item.sourceCaptureId) : false);
}

function sharesSource(left: string[], right: string[]): boolean {
  if (left.length === 0 || right.length === 0) {
    return false;
  }
  const rightSet = new Set(right);
  return left.some(item => rightSet.has(item));
}

function renderList(items: string[], emptyText: string): string {
  if (items.length === 0) {
    return `<div class="empty">${escapeHtml(emptyText)}</div>`;
  }
  return `<ul>${items.join('')}</ul>`;
}

function shortText(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 3)}...` : value;
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
