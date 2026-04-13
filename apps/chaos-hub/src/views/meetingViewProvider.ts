import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';

type MeetingState =
  | { phase: 'setup' }
  | { phase: 'recording'; meetingId: string; captureId: string; systemAudio: boolean; startedAt: number }
  | { phase: 'transcribing' }
  | { phase: 'review'; captureId: string; result: MeetingResult }
  | { phase: 'done' };

interface MeetingResult {
  summary: string;
  tasks: Array<{ title: string; dueHint?: string | null; notes?: string | null }>;
  shoppingItems: Array<{ name: string; quantity?: string | null; store?: string | null }>;
  notes: Array<{ title: string; content: string }>;
  fullTranscript: string;
  micTranscript: string;
  sysTranscript: string;
  title: string;
  speaker: string;
}

export class MeetingViewProvider {
  private panel: vscode.WebviewPanel | undefined;
  private state: MeetingState = { phase: 'setup' };
  private tickInterval: NodeJS.Timeout | undefined;
  private logoUri: vscode.Uri | undefined;

  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly brainClient: AiRouterClient,
    private readonly extensionUri: vscode.Uri,
  ) {}

  async show(): Promise<void> {
    if (this.panel) {
      this.panel.reveal();
      return;
    }

    this.panel = vscode.window.createWebviewPanel(
      'chaos.meeting',
      'Meeting Mode',
      vscode.ViewColumn.Beside,
      { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, 'media')] }
    );
    this.logoUri = this.panel.webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png'));

    this.panel.onDidDispose(() => {
      this.panel = undefined;
      if (this.tickInterval) { clearInterval(this.tickInterval); }
    });

    this.panel.webview.onDidReceiveMessage(async (msg) => {
      switch (msg.type) {
        case 'start': await this.handleStart(msg.title, msg.speaker); break;
        case 'stop': await this.handleStop(); break;
        case 'analyze': await this.handleAnalyze(); break;
        case 'accept': await this.handleAccept(msg.captureId, msg.result); break;
        case 'dismiss': this.panel?.dispose(); break;
      }
    });

    this.render();
  }

  private async handleStart(title: string, speaker: string): Promise<void> {
    try {
      const res = await this.captureClient.startMeeting(title, speaker);
      this.state = { phase: 'recording', meetingId: res.meeting_id, captureId: res.capture_id, systemAudio: res.system_audio, startedAt: Date.now() };
      this.render();

      if (!res.system_audio) {
        void vscode.window.showWarningMessage('System audio not captured — only microphone recorded. Make sure WASAPI loopback is available.');
      }

      // Tick every second to update the timer
      this.tickInterval = setInterval(() => this.render(), 1000);
    } catch (err) {
      void vscode.window.showErrorMessage(`Failed to start meeting: ${err}`);
    }
  }

  private async handleStop(): Promise<void> {
    if (this.state.phase !== 'recording') { return; }
    if (this.tickInterval) { clearInterval(this.tickInterval); this.tickInterval = undefined; }

    const { meetingId } = this.state;
    this.state = { phase: 'transcribing' };
    this.render();

    try {
      const res = await this.captureClient.stopMeeting(meetingId);
      // Store transcripts so analyze can use them
      (this.state as any)._pending = res;
      this.state = { phase: 'transcribing' };
      this.render();

      // Auto-proceed to analyze if transcripts available
      await this.runAnalyze(res.capture_id, res.mic_transcript ?? '', res.sys_transcript ?? '');
    } catch (err) {
      void vscode.window.showErrorMessage(`Failed to stop meeting: ${err}`);
      this.state = { phase: 'setup' };
      this.render();
    }
  }

  private async handleAnalyze(): Promise<void> {
    // Called if user manually triggers re-analysis
    if (this.state.phase !== 'review') { return; }
    const { captureId, result } = this.state;
    await this.runAnalyze(captureId, result.micTranscript, result.sysTranscript);
  }

  private async runAnalyze(captureId: string, micTranscript: string, sysTranscript: string): Promise<void> {
    // We need title/speaker — read them from transcribing state
    let title = 'Meeting';
    let speaker = 'Other';

    this.state = { phase: 'transcribing' };
    this.render();

    try {
      // Get the capture to read title/speaker from it
      const captures = await this.captureClient.listCaptures();
      const cap = captures.find(c => c.id === captureId);
      if (cap) {
        const lines = (cap.rawContent || cap.transcript).split('\n');
        title = lines[0]?.replace('Meeting: ', '') ?? title;
        speaker = lines[1]?.replace('With: ', '') ?? speaker;
      }

      const analysis = await this.brainClient.analyzeMeeting({ title, speaker, mic_transcript: micTranscript, sys_transcript: sysTranscript });
      this.state = {
        phase: 'review',
        captureId,
        result: { ...analysis, micTranscript, sysTranscript, title, speaker },
      };
      this.render();
    } catch (err) {
      void vscode.window.showErrorMessage(`Meeting analysis failed: ${err}`);
      this.state = { phase: 'setup' };
      this.render();
    }
  }

  private async handleAccept(captureId: string, result: MeetingResult): Promise<void> {
    let created = 0;
    for (const task of result.tasks) {
      await this.captureClient.createTask({ title: task.title, notes: task.notes ?? null, dueHint: task.dueHint ?? null, sourceCaptureId: captureId });
      created++;
    }
    for (const item of result.shoppingItems) {
      await this.captureClient.createShoppingItem({ name: item.name, quantity: item.quantity ?? null, store: item.store ?? null, sourceCaptureId: captureId });
      created++;
    }
    // Always save full transcript as a note
    await this.captureClient.createNote({ title: `Meeting: ${result.title}`, content: `${result.summary}\n\n${result.fullTranscript}`, sourceCaptureId: captureId });
    for (const note of result.notes) {
      await this.captureClient.createNote({ title: note.title, content: note.content, sourceCaptureId: captureId });
      created++;
    }
    await this.captureClient.archiveCapture(captureId);
    await vscode.commands.executeCommand('chaos.refreshAll');

    this.state = { phase: 'done' };
    this.render();
    void vscode.window.showInformationMessage(`Meeting processed: ${created} item(s) created or updated.`);
  }

  private render(): void {
    if (!this.panel) { return; }
    this.panel.webview.html = this.buildHtml();
  }

  private elapsed(): string {
    if (this.state.phase !== 'recording') { return '0:00'; }
    const secs = Math.floor((Date.now() - this.state.startedAt) / 1000);
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    return `${m}:${s.toString().padStart(2, '0')}`;
  }

  private buildHtml(): string {
    const s = this.state;
    const logoTag = this.logoUri
      ? `<img src="${this.logoUri}" style="height:48px; margin-bottom:10px; display:block" alt="CHA_OS" />`
      : '';

    const css = `
      body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 20px; max-width: 640px; }
      h1 { font-size: 1.3em; }
      h2 { font-size: 1em; color: var(--vscode-descriptionForeground); margin-top: 20px; }
      input[type=text] { width: 100%; padding: 6px 10px; margin-top: 4px; background: var(--vscode-input-background); color: var(--vscode-input-foreground); border: 1px solid var(--vscode-input-border); border-radius: 4px; box-sizing: border-box; }
      label { display: block; margin-top: 14px; font-weight: 600; font-size: 0.9em; }
      button { padding: 8px 20px; border: none; border-radius: 4px; cursor: pointer; font-size: 0.9em; margin-top: 16px; margin-right: 8px; }
      .btn-primary { background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
      .btn-primary:hover { background: var(--vscode-button-hoverBackground); }
      .btn-danger { background: #c0392b; color: #fff; }
      .btn-danger:hover { background: #e74c3c; }
      .btn-secondary { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
      .recording-dot { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #e74c3c; animation: pulse 1s infinite; margin-right: 6px; }
      @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
      .timer { font-size: 2em; font-weight: bold; margin: 16px 0; }
      .badge { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 0.8em; background: var(--vscode-badge-background); color: var(--vscode-badge-foreground); margin-left: 6px; }
      .task-list { list-style: none; padding: 0; }
      .task-list li { padding: 6px 0; border-bottom: 1px solid var(--vscode-editorWidget-border); display: flex; align-items: flex-start; gap: 8px; }
      .task-list li:last-child { border: none; }
      .due { color: var(--vscode-charts-yellow); font-size: 0.8em; }
      .summary { background: var(--vscode-textBlockQuote-background); border-left: 3px solid var(--vscode-textBlockQuote-border); padding: 10px 14px; margin: 12px 0; border-radius: 2px; }
      .spinner { display: inline-block; width: 18px; height: 18px; border: 2px solid var(--vscode-descriptionForeground); border-top-color: var(--vscode-button-background); border-radius: 50%; animation: spin 0.8s linear infinite; margin-right: 8px; vertical-align: middle; }
      @keyframes spin { to { transform: rotate(360deg); } }
    `;

    if (s.phase === 'setup') {
      return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
        ${logoTag}
        <h1>Meeting Mode</h1>
        <p style="color:var(--vscode-descriptionForeground)">Records your mic and speaker audio separately for AI transcription.</p>
        <label>Meeting title</label>
        <input type="text" id="title" placeholder="e.g. Sprint planning, 1:1 with Sarah" />
        <label>Other speaker's name</label>
        <input type="text" id="speaker" placeholder="e.g. Sarah" />
        <br/>
        <button class="btn-primary" onclick="start()">Start Recording</button>
        <script>
          const vscode = acquireVsCodeApi();
          function start() {
            const title = document.getElementById('title').value.trim();
            const speaker = document.getElementById('speaker').value.trim();
            if (!title || !speaker) { alert('Please fill in both fields.'); return; }
            vscode.postMessage({ type: 'start', title, speaker });
          }
          document.addEventListener('keydown', e => { if (e.key === 'Enter') start(); });
        </script>
      </body></html>`;
    }

    if (s.phase === 'recording') {
      const sysLabel = s.systemAudio
        ? '<span class="badge" style="background:#27ae60;color:#fff">mic + speakers</span>'
        : '<span class="badge" style="background:#e67e22;color:#fff">mic only</span>';
      return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
        <h1><span class="recording-dot"></span>Recording ${sysLabel}</h1>
        <div class="timer">${this.elapsed()}</div>
        <p style="color:var(--vscode-descriptionForeground)">Speak freely. Click Stop when the meeting ends.</p>
        <button class="btn-danger" onclick="stop()">Stop Recording</button>
        <script>
          const vscode = acquireVsCodeApi();
          function stop() { vscode.postMessage({ type: 'stop' }); }
        </script>
      </body></html>`;
    }

    if (s.phase === 'transcribing') {
      return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
        <h1>Processing meeting...</h1>
        <p><span class="spinner"></span>Transcribing audio and extracting tasks. This may take a minute.</p>
      </body></html>`;
    }

    if (s.phase === 'review') {
      const r = s.result;
      const taskItems = r.tasks.map(t => `
        <li>
          <span>$(check)</span>
          <span>${t.title}${t.dueHint ? ` <span class="due">(${t.dueHint})</span>` : ''}${t.notes ? `<br/><small style="color:var(--vscode-descriptionForeground)">${t.notes}</small>` : ''}</span>
        </li>`).join('');
      const shopItems = r.shoppingItems.map(s => `<li><span>$(shopping-cart)</span><span>${s.name}${s.quantity ? ` × ${s.quantity}` : ''}</span></li>`).join('');
      const noteItems = r.notes.map(n => `<li><span>$(note)</span><span><strong>${n.title}</strong></span></li>`).join('');

      const resultJson = JSON.stringify({ ...r, captureId: s.captureId }).replace(/</g, '\\u003c').replace(/>/g, '\\u003e');

      return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
        ${logoTag}
        <h1>Meeting: ${r.title}</h1>
        <div class="summary">${r.summary}</div>

        ${r.tasks.length > 0 ? `<h2>My tasks (${r.tasks.length})</h2><ul class="task-list">${taskItems}</ul>` : '<p style="color:var(--vscode-descriptionForeground)">No tasks extracted.</p>'}
        ${r.shoppingItems.length > 0 ? `<h2>Shopping (${r.shoppingItems.length})</h2><ul class="task-list">${shopItems}</ul>` : ''}
        ${r.notes.length > 0 ? `<h2>Notes (${r.notes.length})</h2><ul class="task-list">${noteItems}</ul>` : ''}
        <p style="color:var(--vscode-descriptionForeground);font-size:0.85em">Full transcript will be saved as a note.</p>

        <button class="btn-primary" onclick="accept()">Accept All & Archive</button>
        <button class="btn-secondary" onclick="dismiss()">Dismiss</button>

        <script>
          const vscode = acquireVsCodeApi();
          const result = ${resultJson};
          function accept() { vscode.postMessage({ type: 'accept', captureId: '${s.captureId}', result }); }
          function dismiss() { vscode.postMessage({ type: 'dismiss' }); }
        </script>
      </body></html>`;
    }

    // done
    return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
      <h1>Done!</h1>
      <p>Meeting processed and archived. Check your Tasks, Notes and Shopping views.</p>
      <button class="btn-secondary" onclick="vscode.postMessage({type:'dismiss'})">Close</button>
      <script>const vscode = acquireVsCodeApi();</script>
    </body></html>`;
  }
}
