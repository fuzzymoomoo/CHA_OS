import * as vscode from 'vscode';
import { CaptureServiceClient } from '../services/captureServiceClient';

export async function quickCapture(captureClient: CaptureServiceClient): Promise<void> {
  const text = await vscode.window.showInputBox({
    prompt: 'Drop a thought into CHA_OS',
    placeHolder: 'Buy milk, call mom, random idea, anything...'
  });

  if (!text?.trim()) {
    return;
  }

  await captureClient.ingestText(text.trim());
  await vscode.commands.executeCommand('chaos.refreshAll');
  void vscode.window.showInformationMessage('Captured into Inbox of Doom.');
}
