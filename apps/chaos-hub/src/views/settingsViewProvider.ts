import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';

interface OllamaModel {
  name: string;
  size: number;
  parameter_size: string;
  family: string;
}

interface ProviderConfig {
  provider_priority: string[];
  local_llm_model: string;
  local_llm_url: string;
  claude_enabled: boolean;
}

export class SettingsViewProvider {
  private panel: vscode.WebviewPanel | undefined;

  constructor(
    private readonly brainClient: AiRouterClient,
    private readonly extensionUri: vscode.Uri,
  ) {}

  async show(): Promise<void> {
    if (this.panel) {
      this.panel.reveal();
      return;
    }

    this.panel = vscode.window.createWebviewPanel(
      'chaos.settings',
      'CHA_OS Settings',
      vscode.ViewColumn.One,
      { enableScripts: true, localResourceRoots: [vscode.Uri.joinPath(this.extensionUri, 'media')] }
    );

    this.panel.onDidDispose(() => { this.panel = undefined; });

    this.panel.webview.onDidReceiveMessage(async (msg) => {
      if (msg.type === 'save') {
        await this.saveConfig(msg.config);
      } else if (msg.type === 'refresh') {
        await this.loadAndSend();
      }
    });

    await this.loadAndSend();
  }

  private async loadAndSend(): Promise<void> {
    if (!this.panel) { return; }

    let models: OllamaModel[] = [];
    let config: ProviderConfig | null = null;
    let providers: { active: string | null; available: string[] } = { active: null, available: [] };

    try {
      const resp = await this.brainClient.getSettingsData();
      models = resp.models;
      config = resp.config;
      providers = resp.providers;
    } catch {
      // brain offline
    }

    const logoUri = this.panel.webview.asWebviewUri(vscode.Uri.joinPath(this.extensionUri, 'media', 'chaos-logo.png'));
    this.panel.webview.html = this.getHtml(models, config, providers, logoUri);
  }

  private async saveConfig(config: ProviderConfig): Promise<void> {
    try {
      await this.brainClient.updateProviderConfig(config);
      void vscode.window.showInformationMessage('CHA_OS AI settings saved.');
      await this.loadAndSend();
      await vscode.commands.executeCommand('chaos.refreshAll');
    } catch (err) {
      void vscode.window.showErrorMessage(`Failed to save settings: ${err}`);
    }
  }

  private getHtml(
    models: OllamaModel[],
    config: ProviderConfig | null,
    providers: { active: string | null; available: string[] },
    logoUri: vscode.Uri,
  ): string {
    const currentModel = config?.local_llm_model ?? '';
    const claudeEnabled = config?.claude_enabled ?? true;
    const activeProvider = providers.active ?? 'offline';

    const friendlyNames: Record<string, string> = {
      'chatgpt-claw': 'ChatGPT (OAuth)',
      'openai-api': 'OpenAI API',
      'local-llm': 'Ollama (Local)',
      'claude-cli': 'Claude CLI',
      'heuristic': 'Keywords (Fallback)',
    };

    const modelOptions = models.map(m => {
      const selected = m.name === currentModel ? 'selected' : '';
      const sizeGB = (m.size / 1e9).toFixed(1);
      return `<option value="${m.name}" ${selected}>${m.name} (${m.parameter_size}, ${sizeGB}GB)</option>`;
    }).join('\n');

    const availableList = providers.available
      .map(p => `<span class="badge ${p === activeProvider ? 'active' : ''}">${friendlyNames[p] ?? p}</span>`)
      .join(' ');

    return `<!DOCTYPE html>
<html>
<head>
<style>
  body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 20px; max-width: 600px; }
  h1 { font-size: 1.4em; margin-bottom: 4px; }
  h2 { font-size: 1.1em; margin-top: 24px; margin-bottom: 8px; color: var(--vscode-descriptionForeground); }
  .subtitle { color: var(--vscode-descriptionForeground); font-size: 0.9em; margin-bottom: 20px; }
  label { display: block; margin-top: 14px; font-weight: 600; font-size: 0.9em; }
  select, input[type="text"] {
    width: 100%; padding: 6px 10px; margin-top: 4px;
    background: var(--vscode-input-background); color: var(--vscode-input-foreground);
    border: 1px solid var(--vscode-input-border); border-radius: 4px; font-size: 0.9em;
  }
  .checkbox-row { display: flex; align-items: center; gap: 8px; margin-top: 14px; }
  .checkbox-row input { width: auto; margin: 0; }
  .checkbox-row label { margin: 0; font-weight: normal; }
  .badge {
    display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 0.8em;
    background: var(--vscode-badge-background); color: var(--vscode-badge-foreground);
  }
  .badge.active { background: var(--vscode-testing-iconPassed); color: #fff; }
  .status { margin-top: 8px; }
  button {
    margin-top: 20px; padding: 8px 20px;
    background: var(--vscode-button-background); color: var(--vscode-button-foreground);
    border: none; border-radius: 4px; cursor: pointer; font-size: 0.9em;
  }
  button:hover { background: var(--vscode-button-hoverBackground); }
  .btn-row { display: flex; gap: 8px; }
  .hint { color: var(--vscode-descriptionForeground); font-size: 0.8em; margin-top: 2px; }
</style>
</head>
<body>
  <img src="${logoUri}" style="height:56px; margin-bottom:12px; display:block" alt="CHA_OS" />
  <h1>CHA_OS Brain Settings</h1>
  <p class="subtitle">Configure which AI does your thinking.</p>

  <h2>Provider Status</h2>
  <div class="status">Active: <strong>${friendlyNames[activeProvider] ?? activeProvider}</strong></div>
  <div class="status" style="margin-top:6px">Available: ${availableList || '<em>none</em>'}</div>

  <h2>Local LLM (Ollama)</h2>
  <label for="model">Model</label>
  <select id="model">
    ${models.length === 0 ? '<option value="">No models found — is Ollama running?</option>' : modelOptions}
  </select>
  <p class="hint">Pick a model from your local Ollama. Instruct models work best for classification.</p>

  <h2>Claude CLI</h2>
  <div class="checkbox-row">
    <input type="checkbox" id="claude" ${claudeEnabled ? 'checked' : ''} />
    <label for="claude">Enable Claude CLI as fallback</label>
  </div>
  <p class="hint">Uses your existing Claude Code auth. Slower but smarter than local models.</p>

  <div class="btn-row">
    <button onclick="save()">Save</button>
    <button onclick="refresh()" style="background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground);">Refresh</button>
  </div>

  <script>
    const vscode = acquireVsCodeApi();

    function save() {
      const model = document.getElementById('model').value;
      const claudeEnabled = document.getElementById('claude').checked;

      // Build priority list: local-llm first (if model selected), then claude if enabled, always heuristic last
      const priority = [];
      if (model) { priority.push('local-llm'); }
      if (claudeEnabled) { priority.push('claude-cli'); }
      priority.push('heuristic');

      vscode.postMessage({
        type: 'save',
        config: {
          provider_priority: priority,
          local_llm_model: model,
          local_llm_url: 'http://localhost:11434',
          claude_enabled: claudeEnabled,
        }
      });
    }

    function refresh() {
      vscode.postMessage({ type: 'refresh' });
    }
  </script>
</body>
</html>`;
  }
}
