import * as vscode from 'vscode';
import { ClassificationResult, CaptureItem } from '../models/types';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { buildTaskNotes } from '../utils/taskContext';

export class InboxReviewPanel {
  private panel: vscode.WebviewPanel | undefined;
  private currentCaptureId: string | undefined;
  private acceptInFlight = false;

  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly brainClient: AiRouterClient,
  ) {}

  async show(captureId?: string): Promise<void> {
    const chosenId = captureId ?? await this.pickCaptureId();
    if (!chosenId) {
      return;
    }

    this.currentCaptureId = chosenId;
    if (!this.panel) {
      this.panel = vscode.window.createWebviewPanel(
        'chaos.inboxReview',
        'CHA_OS Inbox Review',
        vscode.ViewColumn.One,
        { enableScripts: true, retainContextWhenHidden: true }
      );
      this.panel.onDidDispose(() => {
        this.panel = undefined;
        this.currentCaptureId = undefined;
        this.acceptInFlight = false;
      });
      this.panel.webview.onDidReceiveMessage(async (message: { type: string; payload?: any }) => {
        switch (message.type) {
          case 'accept':
            if (this.acceptInFlight) {
              return;
            }
            this.acceptInFlight = true;
            try {
              await this.accept(message.payload);
            } catch (error) {
              this.postWebviewMessage({ type: 'accept-complete', ok: false });
              void vscode.window.showErrorMessage(`Inbox review accept failed: ${formatError(error)}`);
            } finally {
              this.acceptInFlight = false;
            }
            break;
          case 'archive':
            await this.archiveCurrent();
            break;
          case 'refresh':
            if (this.currentCaptureId) {
              await this.render(this.currentCaptureId);
            }
            break;
          case 'choose':
            await this.show();
            break;
        }
      });
    } else {
      this.panel.reveal();
    }

    await this.render(chosenId);
  }

  private async pickCaptureId(): Promise<string | undefined> {
    const captures = await this.captureClient.listCaptures(30);
    const pick = await vscode.window.showQuickPick(
      captures.map(capture => ({
        label: shortText(capture.aiSummary || capture.transcript || capture.rawContent, 90),
        description: capture.aiType || capture.status,
        id: capture.id,
      })),
      { placeHolder: 'Choose a capture to review' }
    );
    return pick?.id;
  }

  private async render(captureId: string): Promise<void> {
    if (!this.panel) {
      return;
    }

    const capture = await this.captureClient.getCapture(captureId);
    const sourceText = capture.transcript || capture.rawContent;
    const result = await this.brainClient.classifyCapture(capture.id, sourceText, capture.sourceType);
    await this.captureClient.updateClassification(capture.id, {
      aiType: result.classification,
      aiConfidence: result.confidence,
      aiSummary: result.summary,
      status: 'triaged',
    });

    this.panel.title = `Inbox Review: ${shortText(result.summary || sourceText, 50)}`;
    this.panel.webview.html = this.getHtml(capture, result);
  }

  private async accept(payload: {
    captureId: string;
    tasks: Array<{ include: boolean; title: string; dueHint?: string | null; notes?: string | null }>;
    shoppingItems: Array<{ include: boolean; name: string; quantity?: string | null; store?: string | null; notes?: string | null }>;
    notes: Array<{ include: boolean; title: string; content: string }>;
    summary: string;
  }): Promise<void> {
    const capture = await this.captureClient.getCapture(payload.captureId);
    let created = 0;

    for (const task of payload.tasks.filter(item => item.include && item.title.trim())) {
      await this.captureClient.createTask({
        title: task.title.trim(),
        notes: buildTaskNotes(capture, payload.summary, task.notes ?? null),
        dueHint: task.dueHint ?? null,
        sourceCaptureId: payload.captureId,
      });
      created += 1;
    }

    for (const item of payload.shoppingItems.filter(entry => entry.include && entry.name.trim())) {
      await this.captureClient.createShoppingItem({
        name: item.name.trim(),
        quantity: item.quantity ?? null,
        store: item.store ?? null,
        notes: item.notes ?? null,
        sourceCaptureId: payload.captureId,
      });
      created += 1;
    }

    for (const note of payload.notes.filter(entry => entry.include && entry.title.trim())) {
      await this.captureClient.createNote({
        title: note.title.trim(),
        content: note.content,
        sourceCaptureId: payload.captureId,
      });
      created += 1;
    }

    await this.captureClient.archiveCapture(payload.captureId);
    await vscode.commands.executeCommand('chaos.refreshAll');
    void vscode.window.showInformationMessage(`Created or updated ${created} item(s) and archived the capture.`);
    await this.loadNextOrEmpty(payload.captureId);
  }

  private async archiveCurrent(): Promise<void> {
    if (!this.currentCaptureId) {
      return;
    }
    await this.captureClient.archiveCapture(this.currentCaptureId);
    await vscode.commands.executeCommand('chaos.refreshAll');
    await this.loadNextOrEmpty(this.currentCaptureId);
  }

  private async loadNextOrEmpty(previousId: string): Promise<void> {
    if (!this.panel) {
      return;
    }
    const remaining = await this.captureClient.listCaptures(30);
    const next = remaining.find(item => item.id !== previousId);
    if (next) {
      this.currentCaptureId = next.id;
      await this.render(next.id);
      return;
    }
    this.currentCaptureId = undefined;
    this.panel.webview.html = this.getEmptyHtml();
  }

  private postWebviewMessage(message: unknown): void {
    void this.panel?.webview.postMessage(message);
  }

  private getHtml(capture: CaptureItem, result: ClassificationResult): string {
    const listenMode = capture.sourceType === 'listen';
    const title = listenMode ? 'Listen Session Review' : 'Inbox Review';
    const subtitle = listenMode
      ? 'Review the full Listen Mode session before it becomes tasks or shopping items.'
      : 'Review the full capture before it gets compressed into shorter artifacts.';

    const payload = JSON.stringify({
      captureId: capture.id,
      summary: result.summary,
      tasks: result.suggestedTasks.map(task => ({
        include: true,
        title: task.title,
        dueHint: task.dueHint ?? '',
        notes: task.notes ?? '',
      })),
      shoppingItems: result.suggestedShoppingItems.map(item => ({
        include: true,
        name: item.name,
        quantity: item.quantity ?? '',
        store: item.store ?? '',
        notes: item.notes ?? '',
      })),
      notes: result.suggestedNotes.map(note => ({
        include: true,
        title: note.title,
        content: note.content,
      })),
    }).replace(/</g, '\\u003c');

    const taskRows = result.suggestedTasks.length > 0
      ? result.suggestedTasks.map((task, index) => `
          <div class="editable">
            <label><input type="checkbox" data-kind="task-include" data-index="${index}" checked> Task</label>
            <input type="text" data-kind="task-title" data-index="${index}" value="${attr(task.title)}">
            <input type="text" data-kind="task-due" data-index="${index}" value="${attr(task.dueHint || '')}" placeholder="Due hint">
            <textarea data-kind="task-notes" data-index="${index}" placeholder="Task context">${escapeHtml(task.notes || '')}</textarea>
          </div>
        `).join('')
      : `<div class="empty">No tasks suggested.</div>`;

    const shoppingRows = result.suggestedShoppingItems.length > 0
      ? result.suggestedShoppingItems.map((item, index) => `
          <div class="editable">
            <label><input type="checkbox" data-kind="shopping-include" data-index="${index}" checked> Shopping</label>
            <input type="text" data-kind="shopping-name" data-index="${index}" value="${attr(item.name)}">
            <input type="text" data-kind="shopping-quantity" data-index="${index}" value="${attr(item.quantity || '')}" placeholder="Quantity">
            <input type="text" data-kind="shopping-store" data-index="${index}" value="${attr(item.store || '')}" placeholder="Store">
            <textarea data-kind="shopping-notes" data-index="${index}" placeholder="Shopping context">${escapeHtml(item.notes || '')}</textarea>
          </div>
        `).join('')
      : `<div class="empty">${listenMode ? 'No shopping items suggested for this session.' : 'No shopping items suggested.'}</div>`;

    const noteRows = result.suggestedNotes.length > 0
      ? result.suggestedNotes.map((note, index) => `
          <div class="editable">
            <label><input type="checkbox" data-kind="note-include" data-index="${index}" checked> Note</label>
            <input type="text" data-kind="note-title" data-index="${index}" value="${attr(note.title)}">
            <textarea data-kind="note-content" data-index="${index}" placeholder="Note content">${escapeHtml(note.content)}</textarea>
          </div>
        `).join('')
      : `<div class="empty">${listenMode ? 'Listen Mode v1 does not generate notes.' : 'No notes suggested.'}</div>`;

    return `<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 18px; max-width: 920px; }
    h1 { margin: 0 0 6px; font-size: 1.2em; }
    .subtitle { color: var(--vscode-descriptionForeground); margin-bottom: 16px; }
    .hero, .section { border: 1px solid var(--vscode-panel-border); background: var(--vscode-editorWidget-background); border-radius: 10px; padding: 14px; margin-bottom: 14px; }
    .summary { font-weight: 600; margin-bottom: 8px; }
    .capture { white-space: pre-wrap; line-height: 1.5; color: var(--vscode-descriptionForeground); }
    .editable { border-top: 1px solid var(--vscode-panel-border); padding-top: 10px; margin-top: 10px; display: grid; gap: 8px; }
    .editable:first-child { border-top: none; padding-top: 0; margin-top: 0; }
    input[type=text], textarea {
      width: 100%;
      box-sizing: border-box;
      padding: 8px 10px;
      background: var(--vscode-input-background);
      color: var(--vscode-input-foreground);
      border: 1px solid var(--vscode-input-border);
      border-radius: 6px;
      font-family: inherit;
    }
    textarea { min-height: 72px; resize: vertical; }
    .actions { display: flex; gap: 8px; margin-top: 14px; }
    button {
      padding: 9px 14px;
      border: none;
      border-radius: 6px;
      cursor: pointer;
      background: var(--vscode-button-background);
      color: var(--vscode-button-foreground);
    }
    button.secondary { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
    .empty { color: var(--vscode-descriptionForeground); }
  </style>
</head>
<body>
  <h1>${title}</h1>
  <div class="subtitle">${subtitle}</div>

  <div class="hero">
    <div class="summary">${escapeHtml(result.summary)}</div>
    <div class="subtitle">Source: ${escapeHtml(capture.sourceType)} | Classification: ${escapeHtml(result.classification)} | Confidence: ${result.confidence.toFixed(2)}</div>
    <div class="capture">${escapeHtml(capture.transcript || capture.rawContent)}</div>
  </div>

  <div class="section">
    <h3>Suggested Tasks</h3>
    ${taskRows}
  </div>

  <div class="section">
    <h3>Suggested Shopping</h3>
    ${shoppingRows}
  </div>

  <div class="section">
    <h3>Suggested Notes</h3>
    ${noteRows}
  </div>

  <div class="actions">
    <button id="accept">Accept Selected</button>
    <button id="archive" class="secondary">Archive Without Converting</button>
    <button id="refresh" class="secondary">Re-run Analysis</button>
    <button id="choose" class="secondary">Choose Another Capture</button>
  </div>

  <script>
    const vscode = acquireVsCodeApi();
    const state = ${payload};

    function collect(kind, fields) {
      return state[kind].map((item, index) => {
        const prefix = kind === 'tasks' ? 'task' : kind === 'shoppingItems' ? 'shopping' : 'note';
        const payload = { include: document.querySelector('[data-kind="' + prefix + '-include"][data-index="' + index + '"]').checked };
        for (const field of fields) {
          const el = document.querySelector('[data-kind="' + prefix + '-' + field + '"][data-index="' + index + '"]');
          payload[field === 'due' ? 'dueHint' : field] = el ? el.value : '';
        }
        return payload;
      });
    }

    document.getElementById('accept').addEventListener('click', () => {
      const acceptButton = document.getElementById('accept');
      if (acceptButton.dataset.busy === 'true') {
        return;
      }
      acceptButton.dataset.busy = 'true';
      acceptButton.disabled = true;
      acceptButton.textContent = 'Accepting...';
      vscode.postMessage({
        type: 'accept',
        payload: {
          captureId: state.captureId,
          summary: state.summary,
          tasks: collect('tasks', ['title', 'due', 'notes']),
          shoppingItems: collect('shoppingItems', ['name', 'quantity', 'store', 'notes']),
          notes: collect('notes', ['title', 'content']),
        }
      });
    });

    document.getElementById('archive').addEventListener('click', () => vscode.postMessage({ type: 'archive' }));
    document.getElementById('refresh').addEventListener('click', () => vscode.postMessage({ type: 'refresh' }));
    document.getElementById('choose').addEventListener('click', () => vscode.postMessage({ type: 'choose' }));

    window.addEventListener('message', (event) => {
      const message = event.data;
      if (message?.type !== 'accept-complete') {
        return;
      }

      const acceptButton = document.getElementById('accept');
      acceptButton.dataset.busy = 'false';
      acceptButton.disabled = false;
      acceptButton.textContent = 'Accept Selected';
    });
  </script>
</body>
</html>`;
  }

  private getEmptyHtml(): string {
    return `<!DOCTYPE html>
<html>
<body style="font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 24px;">
  <h2>Inbox Review</h2>
  <p style="color: var(--vscode-descriptionForeground);">Nothing left to review right now.</p>
</body>
</html>`;
  }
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

function attr(value: string): string {
  return escapeHtml(value).replace(/\n/g, '&#10;');
}

function formatError(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
