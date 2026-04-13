import * as vscode from 'vscode';
import { CaptureServiceClient } from '../services/captureServiceClient';

interface EmailStatus {
  configured: boolean;
  enabled: boolean;
  username: string | null;
  poll_interval_minutes: number;
  running: boolean;
  last_poll: string | null;
  last_count: number;
  allowed_senders?: string[];
}

export class EmailSettingsViewProvider {
  private panel: vscode.WebviewPanel | undefined;

  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly extensionUri: vscode.Uri,
  ) {}

  async show(): Promise<void> {
    if (this.panel) {
      this.panel.reveal();
      return;
    }

    this.panel = vscode.window.createWebviewPanel(
      'chaos.emailSettings',
      'CHA_OS: Email Setup',
      vscode.ViewColumn.One,
      { enableScripts: true, localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, 'media')] }
    );
    this.panel.onDidDispose(() => { this.panel = undefined; });

    this.panel.webview.onDidReceiveMessage(async (msg) => {
      switch (msg.type) {
        case 'save': await this.save(msg); break;
        case 'updateFilters': await this.updateFilters(msg); break;
        case 'pollNow': await this.pollNow(); break;
        case 'remove': await this.remove(); break;
        case 'refresh': await this.loadAndRender(); break;
      }
    });

    await this.loadAndRender();
  }

  private async loadAndRender(): Promise<void> {
    if (!this.panel) { return; }
    let status: EmailStatus | null = null;
    try {
      status = await this.captureClient.getEmailStatus();
    } catch {
      // capture service offline
    }
    const logoUri = this.panel.webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png'));
    this.panel.webview.html = this.buildHtml(status, logoUri);
  }

  private async save(msg: { username: string; app_password: string; interval: number; enabled: boolean; allowed_senders: string[] }): Promise<void> {
    try {
      const res = await this.captureClient.configureEmail({
        username: msg.username,
        app_password: msg.app_password,
        poll_interval_minutes: msg.interval,
        enabled: msg.enabled,
        allowed_senders: msg.allowed_senders,
      });
      void vscode.window.showInformationMessage(res.message);
      await this.loadAndRender();
      await vscode.commands.executeCommand('chaos.refreshAll');
    } catch (err) {
      void vscode.window.showErrorMessage(`Email setup failed: ${err}`);
    }
  }

  private async updateFilters(msg: { allowed_senders: string[]; interval: number; enabled: boolean }): Promise<void> {
    try {
      const res = await this.captureClient.updateEmailFilters({
        allowed_senders: msg.allowed_senders,
        poll_interval_minutes: msg.interval,
        enabled: msg.enabled,
      });
      void vscode.window.showInformationMessage(res.message);
      await this.loadAndRender();
    } catch (err) {
      void vscode.window.showErrorMessage(`Failed to update filters: ${err}`);
    }
  }

  private async pollNow(): Promise<void> {
    try {
      const res = await this.captureClient.pollEmailNow();
      void vscode.window.showInformationMessage(
        res.new_captures > 0
          ? `Fetched ${res.new_captures} new email(s) into your inbox.`
          : 'No new emails.'
      );
      await vscode.commands.executeCommand('chaos.refreshAll');
      await this.loadAndRender();
    } catch (err) {
      void vscode.window.showErrorMessage(`Poll failed: ${err}`);
    }
  }

  private async remove(): Promise<void> {
    const confirm = await vscode.window.showWarningMessage('Remove email configuration?', { modal: true }, 'Remove');
    if (confirm !== 'Remove') { return; }
    await this.captureClient.removeEmailConfig();
    void vscode.window.showInformationMessage('Email configuration removed.');
    await this.loadAndRender();
  }

  private buildHtml(status: EmailStatus | null, logoUri: vscode.Uri): string {
    const css = `
      body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 20px; max-width: 560px; }
      h1 { font-size: 1.4em; }
      h2 { font-size: 1em; color: var(--vscode-descriptionForeground); margin-top: 24px; }
      label { display: block; margin-top: 14px; font-weight: 600; font-size: 0.9em; }
      input[type=text], input[type=password], input[type=number] {
        width: 100%; padding: 6px 10px; margin-top: 4px; box-sizing: border-box;
        background: var(--vscode-input-background); color: var(--vscode-input-foreground);
        border: 1px solid var(--vscode-input-border); border-radius: 4px; font-size: 0.9em;
      }
      .hint { color: var(--vscode-descriptionForeground); font-size: 0.8em; margin-top: 3px; }
      .checkbox-row { display: flex; align-items: center; gap: 8px; margin-top: 14px; }
      .checkbox-row input { width: auto; }
      button { padding: 7px 18px; border: none; border-radius: 4px; cursor: pointer; font-size: 0.9em; margin-top: 16px; margin-right: 8px; }
      .btn-primary { background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
      .btn-secondary { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); }
      .btn-danger { background: #c0392b; color: #fff; }
      .status-row { display: flex; align-items: center; gap: 8px; margin-top: 10px; }
      .dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
      .dot-green { background: #27ae60; }
      .dot-grey { background: #7f8c8d; }
      .dot-orange { background: #e67e22; }
    `;

    const logoTag = `<img src="${logoUri}" style="height:56px; margin-bottom:12px; display:block" alt="CHA_OS" />`;

    if (!status) {
      return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
        ${logoTag}
        <h1>Email Integration</h1>
        <p style="color:var(--vscode-descriptionForeground)">Capture service is offline.</p>
      </body></html>`;
    }

    if (status.configured) {
      const dotClass = status.running ? 'dot-green' : 'dot-orange';
      const statusText = status.running ? 'Polling actively' : 'Configured but not running';
      const lastPoll = status.last_poll
        ? `Last checked: ${new Date(status.last_poll).toLocaleString()} (${status.last_count} new)`
        : 'Not polled yet';
      const sendersJson = JSON.stringify(status.allowed_senders ?? []).replace(/"/g, '&quot;');
      const senderChips = (status.allowed_senders ?? []).map((s, i) =>
        `<div class="sender-chip"><span>${s}</span><button onclick="removeSender(${i})" title="Remove">\u00d7</button></div>`
      ).join('');

      return `<!DOCTYPE html><html><head><style>${css}
        .sender-chip { display:inline-flex; align-items:center; gap:4px; padding:3px 8px; background:var(--vscode-badge-background); color:var(--vscode-badge-foreground); border-radius:12px; font-size:0.82em; }
        .sender-chip button { background:none; border:none; cursor:pointer; color:inherit; padding:0; font-size:1em; line-height:1; opacity:0.7; }
        .sender-chip button:hover { opacity:1; }
        .section { border:1px solid var(--vscode-panel-border); border-radius:6px; padding:14px; margin-top:16px; }
        .section-title { font-weight:600; font-size:0.9em; margin-bottom:10px; }
      </style></head><body>
        ${logoTag}
        <h1>Email Integration</h1>

        <div class="status-row">
          <span class="dot ${dotClass}"></span>
          <strong>${status.username}</strong> — ${statusText}
        </div>
        <div class="hint" style="margin-top:6px">${lastPoll}</div>

        <button class="btn-primary" style="margin-top:14px" onclick="pollNow()">Check Now</button>
        <button class="btn-danger" style="margin-top:14px" onclick="remove()">Remove</button>

        <div class="section">
          <div class="section-title">Filters &amp; Schedule</div>

          <label>Poll interval (minutes)</label>
          <input type="number" id="interval" value="${status.poll_interval_minutes}" min="1" max="60" style="width:80px" />

          <div class="checkbox-row" style="margin-top:12px">
            <input type="checkbox" id="enabled" ${status.enabled ? 'checked' : ''} />
            <label for="enabled" style="margin:0;font-weight:normal">Enabled</label>
          </div>

          <label style="margin-top:16px">Allowed senders</label>
          <p class="hint">Only emails FROM these addresses will be imported. Leave empty to allow all.</p>
          <div id="sender-list" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;min-height:28px">${senderChips}</div>
          <div style="display:flex;gap:8px;margin-top:8px">
            <input type="text" id="new-sender" placeholder="email@example.com" style="flex:1" />
            <button class="btn-secondary" onclick="addSender()" style="margin-top:0;padding:6px 14px">Add</button>
          </div>
          <input type="hidden" id="senders-data" value="${sendersJson}" />

          <button class="btn-primary" style="margin-top:16px" onclick="saveFilters()">Save Filters</button>
        </div>

        <div class="section">
          <div class="section-title">Change Credentials</div>
          <p class="hint">Only needed if you want to change the Gmail account or app password.</p>
          ${this.credentialFields(status.username ?? '')}
          <button class="btn-secondary" style="margin-top:12px" onclick="saveCredentials()">Update Credentials</button>
        </div>

        <script>
          const vscode = acquireVsCodeApi();
          function pollNow() { vscode.postMessage({ type: 'pollNow' }); }
          function remove() { vscode.postMessage({ type: 'remove' }); }
          ${this.senderScripts()}
          function saveFilters() {
            const senders = JSON.parse(document.getElementById('senders-data').value || '[]');
            vscode.postMessage({
              type: 'updateFilters',
              allowed_senders: senders,
              interval: parseInt(document.getElementById('interval').value) || 5,
              enabled: document.getElementById('enabled').checked,
            });
          }
          function saveCredentials() {
            const email = document.getElementById('cred-email').value.trim();
            const password = document.getElementById('cred-password').value.trim();
            if (!email || !password) { alert('Both email and app password are required.'); return; }
            const senders = JSON.parse(document.getElementById('senders-data').value || '[]');
            vscode.postMessage({
              type: 'save',
              username: email,
              app_password: password,
              interval: parseInt(document.getElementById('interval').value) || 5,
              enabled: document.getElementById('enabled').checked,
              allowed_senders: senders,
            });
          }
        </script>
      </body></html>`;
    }

    return `<!DOCTYPE html><html><head><style>${css}</style></head><body>
      ${logoTag}
      <h1>Email Integration</h1>
      <p style="color:var(--vscode-descriptionForeground)">
        Connect your Gmail inbox. Emails will appear in the Inbox of Doom — your regular Gmail is untouched.
      </p>

      <h2>Setup steps</h2>
      <ol style="color:var(--vscode-descriptionForeground); font-size:0.9em; line-height:1.8">
        <li>Gmail Settings → <em>See all settings</em> → <em>Forwarding and POP/IMAP</em> → Enable IMAP</li>
        <li>Google Account → Security → 2-Step Verification → scroll down → <em>App passwords</em></li>
        <li>Create an app password named "CHA_OS" and paste it below</li>
      </ol>

      ${this.formFields('', 5, true, ['trusted.sender@example.com'])}

      <button class="btn-primary" onclick="save()">Connect Gmail</button>

      <script>
        const vscode = acquireVsCodeApi();
        ${this.senderScripts()}
        function save() {
          const email = document.getElementById('email').value.trim();
          const password = document.getElementById('password').value.trim();
          if (!email || !password) { alert('Please fill in both fields.'); return; }
          const senders = JSON.parse(document.getElementById('senders-data').value || '[]');
          vscode.postMessage({
            type: 'save',
            username: email,
            app_password: password,
            interval: parseInt(document.getElementById('interval').value) || 5,
            enabled: document.getElementById('enabled').checked,
            allowed_senders: senders,
          });
        }
      </script>
    </body></html>`;
  }

  private senderScripts(): string {
    return `
      function getSenders() { return JSON.parse(document.getElementById('senders-data').value || '[]'); }
      function setSenders(arr) { document.getElementById('senders-data').value = JSON.stringify(arr); renderChips(arr); }
      function renderChips(arr) {
        const el = document.getElementById('sender-list');
        el.innerHTML = arr.map((s, i) =>
          '<div class="sender-chip"><span>' + s + '</span>' +
          '<button onclick="removeSender(' + i + ')" title="Remove">\u00d7</button></div>'
        ).join('');
      }
      function addSender() {
        const input = document.getElementById('new-sender');
        const val = input.value.trim().toLowerCase();
        if (!val || !val.includes('@')) { return; }
        const arr = getSenders();
        if (!arr.includes(val)) { arr.push(val); setSenders(arr); }
        input.value = '';
      }
      function removeSender(i) {
        const arr = getSenders();
        arr.splice(i, 1);
        setSenders(arr);
      }
      document.addEventListener('keydown', e => { if (e.target.id === 'new-sender' && e.key === 'Enter') addSender(); });
    `;
  }

  private credentialFields(email: string): string {
    return `
      <label>Gmail address</label>
      <input type="text" id="cred-email" value="${email}" placeholder="you@gmail.com" autocomplete="off" />
      <label>App password</label>
      <input type="password" id="cred-password" placeholder="xxxx xxxx xxxx xxxx" autocomplete="new-password" />
      <p class="hint">16-character Google app password — not your regular Gmail password</p>
    `;
  }

  private formFields(email: string, interval: number, enabled: boolean, allowedSenders: string[] = []): string {
    const senderList = allowedSenders.map((s, i) =>
      `<div class="sender-chip" id="chip-${i}">
        <span>${s}</span>
        <button onclick="removeSender(${i})" title="Remove">×</button>
       </div>`
    ).join('');

    const sendersJson = JSON.stringify(allowedSenders).replace(/"/g, '&quot;');

    return `
      <label>Gmail address</label>
      <input type="text" id="email" value="${email}" placeholder="you@gmail.com" autocomplete="off" />

      <label>App password</label>
      <input type="password" id="password" placeholder="xxxx xxxx xxxx xxxx" autocomplete="new-password" />
      <p class="hint">16-character Google app password — not your regular Gmail password</p>

      <label>Poll interval (minutes)</label>
      <input type="number" id="interval" value="${interval}" min="1" max="60" style="width:80px" />

      <div class="checkbox-row" style="margin-top:12px">
        <input type="checkbox" id="enabled" ${enabled ? 'checked' : ''} />
        <label for="enabled" style="margin:0;font-weight:normal">Enabled</label>
      </div>

      <label style="margin-top:20px">Allowed senders (Inbox of Doom filter)</label>
      <p class="hint">Only emails FROM these addresses will be imported. Leave empty to allow all.</p>
      <div id="sender-list" style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;min-height:28px">${senderList}</div>
      <div style="display:flex;gap:8px;margin-top:8px">
        <input type="text" id="new-sender" placeholder="email@example.com" style="flex:1" />
        <button class="btn-secondary" onclick="addSender()" style="margin-top:0;padding:6px 14px">Add</button>
      </div>
      <input type="hidden" id="senders-data" value="${sendersJson}" />

      <style>
        .sender-chip { display:inline-flex; align-items:center; gap:4px; padding:3px 8px; background:var(--vscode-badge-background); color:var(--vscode-badge-foreground); border-radius:12px; font-size:0.82em; }
        .sender-chip button { background:none; border:none; cursor:pointer; color:inherit; padding:0; font-size:1em; line-height:1; opacity:0.7; }
        .sender-chip button:hover { opacity:1; }
      </style>
    `;
  }
}
