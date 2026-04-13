import * as vscode from 'vscode';

export class SettingsService {
  get captureServiceBaseUrl(): string {
    return vscode.workspace.getConfiguration().get('chaos.captureServiceBaseUrl', 'http://127.0.0.1:8765');
  }

  get brainServiceBaseUrl(): string {
    return vscode.workspace.getConfiguration().get('chaos.brainServiceBaseUrl', 'http://127.0.0.1:8766');
  }
}
