import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { buildTaskNotes } from '../utils/taskContext';
import { CaptureTreeItem } from '../views/treeItems';

export async function createTaskFromCapture(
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
  const suggestedTitle = result.suggestedTasks[0]?.title ?? capture.transcript;

  const title = await vscode.window.showInputBox({
    prompt: 'Task title',
    value: suggestedTitle
  });

  if (!title?.trim()) {
    return;
  }

  const task = await captureClient.createTask({
    title: title.trim(),
    notes: buildTaskNotes(capture, result.summary, result.suggestedTasks[0]?.notes ?? null),
    sourceCaptureId: capture.id,
    dueHint: result.suggestedTasks[0]?.dueHint ?? null
  });

  await vscode.commands.executeCommand('chaos.refreshAll');
  void vscode.window.showInformationMessage(`Task saved: ${task.title}`);
}
