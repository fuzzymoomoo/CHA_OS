import * as vscode from 'vscode';
import { CaptureItem, NoteItem, ShoppingItem, TaskItem } from '../models/types';
import { relativeTime } from '../utils/time';

const TITLE_MAX_LENGTH = 60;

function captureTitle(capture: CaptureItem): string {
  const raw = capture.aiSummary ?? capture.transcript ?? capture.rawContent;
  const firstLine = raw.split(/[\n.!?]/)[0].trim();
  if (firstLine.length <= TITLE_MAX_LENGTH) {
    return firstLine;
  }
  return `${firstLine.slice(0, TITLE_MAX_LENGTH - 3)}...`;
}

function captureIsLong(capture: CaptureItem): boolean {
  const text = capture.transcript ?? capture.rawContent;
  return text.length > TITLE_MAX_LENGTH;
}

export class CaptureTreeItem extends vscode.TreeItem {
  constructor(public readonly capture: CaptureItem) {
    const title = captureTitle(capture);
    const collapsible = captureIsLong(capture)
      ? vscode.TreeItemCollapsibleState.Collapsed
      : vscode.TreeItemCollapsibleState.None;
    super(title, collapsible);

    this.id = capture.id;
    this.description = [capture.aiType ?? capture.status, relativeTime(capture.createdAt)].filter(Boolean).join(' | ');
    this.tooltip = capture.aiSummary ?? capture.transcript ?? capture.rawContent;
    this.contextValue = 'captureItem';

    this.iconPath = capture.status === 'triaged'
      ? new vscode.ThemeIcon('pass', new vscode.ThemeColor('testing.iconPassed'))
      : capture.sourceType === 'listen'
        ? new vscode.ThemeIcon('pulse', new vscode.ThemeColor('charts.green'))
      : capture.sourceType === 'voice'
        ? new vscode.ThemeIcon('mic', new vscode.ThemeColor('charts.yellow'))
        : capture.sourceType === 'email'
          ? new vscode.ThemeIcon('mail', new vscode.ThemeColor('charts.purple'))
          : capture.sourceType === 'meeting'
            ? new vscode.ThemeIcon('device-camera-video', new vscode.ThemeColor('charts.orange'))
            : new vscode.ThemeIcon('comment', new vscode.ThemeColor('charts.blue'));
  }
}

export class CaptureBodyItem extends vscode.TreeItem {
  constructor(text: string) {
    super(text, vscode.TreeItemCollapsibleState.None);
    this.iconPath = new vscode.ThemeIcon('symbol-string', new vscode.ThemeColor('descriptionForeground'));
  }
}

export class TaskTreeItem extends vscode.TreeItem {
  constructor(public readonly task: TaskItem) {
    super(task.title, vscode.TreeItemCollapsibleState.None);
    this.id = task.id;
    const sourceIds = task.sourceCaptureIds || [];
    const sourceLabel = sourceIds.length > 1 ? `${sourceIds.length} sources` : undefined;
    this.description = [task.dueHint, sourceLabel, task.status].filter(Boolean).join(' | ');
    this.tooltip = task.notes ?? task.title;
    this.contextValue = 'taskItem';
    this.iconPath = task.status === 'done'
      ? new vscode.ThemeIcon('pass-filled', new vscode.ThemeColor('testing.iconPassed'))
      : new vscode.ThemeIcon('circle-large-outline');
  }
}

export class ShoppingTreeItem extends vscode.TreeItem {
  constructor(public readonly item: ShoppingItem) {
    const label = item.quantity ? `${item.name} (${item.quantity})` : item.name;
    super(label, vscode.TreeItemCollapsibleState.None);
    this.id = item.id;
    this.description = item.store ?? undefined;
    this.contextValue = 'shoppingItem';
    this.iconPath = item.checked
      ? new vscode.ThemeIcon('pass-filled', new vscode.ThemeColor('testing.iconPassed'))
      : new vscode.ThemeIcon('circle-large-outline');
  }
}

export class NoteTreeItem extends vscode.TreeItem {
  constructor(public readonly note: NoteItem) {
    super(note.title, vscode.TreeItemCollapsibleState.None);
    this.id = note.id;
    this.description = relativeTime(note.createdAt);
    this.tooltip = note.content;
    this.contextValue = 'noteItem';
    this.iconPath = new vscode.ThemeIcon('note');
  }
}

export class SimpleTreeItem extends vscode.TreeItem {
  constructor(label: string, description?: string, icon?: string, command?: vscode.Command) {
    super(label, vscode.TreeItemCollapsibleState.None);
    this.description = description;
    if (icon) {
      this.iconPath = new vscode.ThemeIcon(icon);
    }
    if (command) {
      this.command = command;
    }
  }
}
