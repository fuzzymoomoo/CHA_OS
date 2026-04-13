import * as vscode from 'vscode';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { TaskDedupeSuggestion, TaskDuplicateCandidate, TaskItem } from '../models/types';
import { TaskTreeItem } from '../views/treeItems';

interface ReviewResult {
  merged: boolean;
  targetTaskId: string | null;
}

interface DuplicateCandidatePick extends vscode.QuickPickItem {
  taskId: string;
}

export async function reviewTaskDuplicates(
  captureClient: CaptureServiceClient,
  brainClient: AiRouterClient,
  taskIdOrItem?: string | TaskTreeItem,
): Promise<ReviewResult> {
  const focusTask = await resolveTask(captureClient, taskIdOrItem);
  if (!focusTask) {
    return { merged: false, targetTaskId: null };
  }

  const heuristicCandidates = await captureClient.getTaskDuplicateCandidates(focusTask.id, {
    soft: true,
    limit: 12,
  });
  if (heuristicCandidates.length === 0) {
    void vscode.window.showInformationMessage(`No likely duplicate candidates found for "${focusTask.title}" yet.`);
    return { merged: false, targetTaskId: focusTask.id };
  }

  const aiSuggestions = await getAiSuggestions(brainClient, focusTask, heuristicCandidates);
  const picks = buildCandidatePicks(heuristicCandidates, aiSuggestions);
  const selected = await vscode.window.showQuickPick(picks, {
    canPickMany: true,
    placeHolder: `Select tasks to merge into "${focusTask.title}"`,
    title: 'Review Duplicate Tasks',
  });

  if (!selected || selected.length === 0) {
    return { merged: false, targetTaskId: focusTask.id };
  }

  const confirm = await vscode.window.showWarningMessage(
    `Merge ${selected.length} task(s) into "${focusTask.title}"? Their notes and source provenance will be preserved.`,
    { modal: true },
    'Merge Tasks',
  );
  if (confirm !== 'Merge Tasks') {
    return { merged: false, targetTaskId: focusTask.id };
  }

  const merged = await captureClient.consolidateTasks({
    targetTaskId: focusTask.id,
    mergedTaskIds: selected.map(item => item.taskId),
  });
  await vscode.commands.executeCommand('chaos.refreshAll');
  void vscode.window.showInformationMessage(
    `Merged ${selected.length} duplicate task(s) into "${merged.title}".`,
  );
  return { merged: true, targetTaskId: merged.id };
}

async function resolveTask(
  captureClient: CaptureServiceClient,
  taskIdOrItem?: string | TaskTreeItem,
): Promise<TaskItem | null> {
  const taskId = typeof taskIdOrItem === 'string'
    ? taskIdOrItem
    : taskIdOrItem instanceof TaskTreeItem
      ? taskIdOrItem.task.id
      : undefined;

  if (taskId) {
    return captureClient.getTask(taskId);
  }

  const tasks = await captureClient.listTasks();
  const pick = await vscode.window.showQuickPick(
    tasks.map(task => ({
      label: task.title,
      description: [task.dueHint, task.status].filter(Boolean).join(' | '),
      detail: summarizeTask(task),
      taskId: task.id,
    })),
    { placeHolder: 'Choose the task you want to keep and merge duplicates into' },
  );

  if (!pick) {
    return null;
  }
  return captureClient.getTask(pick.taskId);
}

async function getAiSuggestions(
  brainClient: AiRouterClient,
  focusTask: TaskItem,
  heuristicCandidates: TaskDuplicateCandidate[],
): Promise<Map<string, TaskDedupeSuggestion>> {
  try {
    const suggestions = await brainClient.reviewTaskDuplicates({
      focusTask,
      candidates: heuristicCandidates.map(candidate => candidate.task),
    });
    return new Map(suggestions.map(suggestion => [suggestion.taskId, suggestion]));
  } catch {
    return new Map();
  }
}

function buildCandidatePicks(
  candidates: TaskDuplicateCandidate[],
  aiSuggestions: Map<string, TaskDedupeSuggestion>,
): DuplicateCandidatePick[] {
  return candidates.map(candidate => {
    const ai = aiSuggestions.get(candidate.task.id);
    const heuristics = `Heuristic ${Math.round(candidate.score * 100)}%`;
    const aiLabel = ai ? ` | AI ${Math.round(ai.confidence * 100)}%` : '';
    const detail = [
      candidate.reason,
      ai?.reason,
      summarizeTask(candidate.task),
    ].filter(Boolean).join(' | ');

    return {
      label: candidate.task.title,
      description: `${heuristics}${aiLabel}${candidate.task.dueHint ? ` | Due ${candidate.task.dueHint}` : ''}`,
      detail,
      picked: Boolean(ai && ai.confidence >= 0.72) || candidate.score >= 0.88,
      taskId: candidate.task.id,
    };
  });
}

function summarizeTask(task: TaskItem): string {
  const sourceIds = task.sourceCaptureIds || [];
  const provenance = sourceIds.length > 0
    ? `${sourceIds.length} source${sourceIds.length === 1 ? '' : 's'}`
    : 'no linked source';
  const notes = task.notes?.trim() ? task.notes.trim().replace(/\s+/g, ' ') : '';
  return [provenance, notes ? shortText(notes, 120) : 'no saved notes'].join(' | ');
}

function shortText(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max - 3)}...` : value;
}
