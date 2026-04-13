import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { CaptureTreeItem } from '../views/treeItems';

export async function createShoppingItemFromCapture(
  captureClient: CaptureServiceClient,
  brainClient: AiRouterClient,
  item?: CaptureTreeItem
): Promise<void> {
  const capture = item?.capture;
  if (!capture) {
    void vscode.window.showWarningMessage('Use this from an Inbox of Doom item for now.');
    return;
  }

  const result = await brainClient.classifyCapture(capture.id, capture.transcript || capture.rawContent, capture.sourceType);
  const suggestion = result.suggestedShoppingItems[0]?.name ?? capture.transcript;

  const name = await vscode.window.showInputBox({
    prompt: 'Shopping item',
    value: suggestion
  });

  if (!name?.trim()) {
    return;
  }

  await captureClient.createShoppingItem({
    name: name.trim(),
    sourceCaptureId: capture.id,
    store: result.suggestedShoppingItems[0]?.store ?? null,
    quantity: result.suggestedShoppingItems[0]?.quantity ?? null,
    notes: result.suggestedShoppingItems[0]?.notes ?? null
  });

  await vscode.commands.executeCommand('chaos.refreshAll');
  void vscode.window.showInformationMessage(`Shopping item created: ${name}`);
}
