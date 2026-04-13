import * as vscode from 'vscode';
import { CaptureItem, ClassificationResult } from '../models/types';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { buildTaskNotes } from '../utils/taskContext';
import { CaptureTreeItem } from '../views/treeItems';

async function pickCapture(captureClient: CaptureServiceClient): Promise<CaptureItem | undefined> {
  const captures = await captureClient.listCaptures();
  const pick = await vscode.window.showQuickPick(
    captures.map((capture) => ({
      label: capture.transcript || capture.rawContent,
      description: capture.aiType ?? capture.status,
      id: capture.id,
      capture,
    })),
    { placeHolder: 'Choose a capture to process' }
  );

  return pick?.capture;
}

function buildSuggestionSummary(result: ClassificationResult): string {
  const parts: string[] = [];
  if (result.suggestedTasks.length > 0) {
    const names = result.suggestedTasks.map(t => t.title).join(', ');
    parts.push(`${result.suggestedTasks.length} task(s): ${names}`);
  }
  if (result.suggestedShoppingItems.length > 0) {
    const names = result.suggestedShoppingItems.map(s => s.name).join(', ');
    parts.push(`${result.suggestedShoppingItems.length} shopping: ${names}`);
  }
  if (result.suggestedNotes.length > 0) {
    const names = result.suggestedNotes.map(n => n.title).join(', ');
    parts.push(`${result.suggestedNotes.length} note(s): ${names}`);
  }
  return parts.join(' · ');
}

async function acceptSuggestions(
  captureClient: CaptureServiceClient,
  capture: CaptureItem,
  result: ClassificationResult
): Promise<number> {
  let created = 0;

  for (const task of result.suggestedTasks) {
    await captureClient.createTask({
      title: task.title,
      notes: buildTaskNotes(capture, result.summary, task.notes ?? null),
      dueHint: task.dueHint ?? null,
      sourceCaptureId: capture.id,
    });
    created++;
  }

  for (const item of result.suggestedShoppingItems) {
    await captureClient.createShoppingItem({
      name: item.name,
      quantity: item.quantity ?? null,
      store: item.store ?? null,
      notes: item.notes ?? null,
      sourceCaptureId: capture.id,
    });
    created++;
  }

  for (const note of result.suggestedNotes) {
    await captureClient.createNote({
      title: note.title,
      content: note.content,
      sourceCaptureId: capture.id,
    });
    created++;
  }

  return created;
}

export async function processSelectedCapture(
  captureClient: CaptureServiceClient,
  brainClient: AiRouterClient,
  item?: CaptureTreeItem
): Promise<void> {
  const selected = item
    ? item.capture
    : await pickCapture(captureClient);

  if (!selected) {
    return;
  }

  await vscode.window.withProgress(
    { location: vscode.ProgressLocation.Notification, title: 'CHA_OS Brain is thinking...' },
    async () => {
      const sourceText = selected.transcript || selected.rawContent;
      const result = await brainClient.classifyCapture(selected.id, sourceText, selected.sourceType);

      // Save classification
      await captureClient.updateClassification(selected.id, {
        aiType: result.classification,
        aiConfidence: result.confidence,
        aiSummary: result.summary,
        status: 'triaged'
      });

      await vscode.commands.executeCommand('chaos.refreshAll');

      const totalSuggestions = result.suggestedTasks.length
        + result.suggestedShoppingItems.length
        + result.suggestedNotes.length;

      if (totalSuggestions === 0) {
        void vscode.window.showInformationMessage(
          `Classified as '${result.classification}': ${result.summary}`
        );
        return;
      }

      // Show suggestions and offer to accept
      const suggestionText = buildSuggestionSummary(result);
      const choice = await vscode.window.showInformationMessage(
        `${result.summary}\n\nSuggestions: ${suggestionText}`,
        { modal: false },
        'Accept All',
        'Dismiss'
      );

      if (choice === 'Accept All') {
        const created = await acceptSuggestions(captureClient, selected, result);
        await captureClient.archiveCapture(selected.id);
        await vscode.commands.executeCommand('chaos.refreshAll');
        void vscode.window.showInformationMessage(
          `Created or updated ${created} item(s) and archived the capture.`
        );
      }
    }
  );
}
