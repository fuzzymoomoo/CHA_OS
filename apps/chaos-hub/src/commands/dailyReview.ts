import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';

export async function runDailyReview(captureClient: CaptureServiceClient, brainClient: AiRouterClient): Promise<void> {
  try {
    const [captures, tasks] = await Promise.all([
      captureClient.listCaptures(10),
      captureClient.listTasks()
    ]);

    const result = await brainClient.runDailyReview({
      captures: captures.map((capture) => capture.transcript || capture.rawContent),
      tasks: tasks.map((task) => task.title)
    });

    await vscode.window.showInformationMessage('Daily review complete. See output for details.');
    const panel = vscode.window.createOutputChannel('CHA_OS Review');
    panel.clear();
    panel.appendLine('CHA_OS Daily Review');
    panel.appendLine('===================');
    panel.appendLine(result.summary);
    panel.appendLine('');
    panel.appendLine('Top 3');
    for (const item of result.topThree) {
      panel.appendLine(`- ${item}`);
    }
    panel.show(true);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    await vscode.window.showErrorMessage(`Daily review failed: ${message}`);
  }
}
