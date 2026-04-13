import * as vscode from 'vscode';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { CaptureTreeItem, CaptureBodyItem } from './treeItems';

type InboxItem = CaptureTreeItem | CaptureBodyItem;

export class InboxViewProvider implements vscode.TreeDataProvider<InboxItem> {
  private readonly emitter = new vscode.EventEmitter<InboxItem | undefined | void>();
  readonly onDidChangeTreeData = this.emitter.event;

  constructor(private readonly captureClient: CaptureServiceClient) {}

  refresh(): void {
    this.emitter.fire();
  }

  getTreeItem(element: InboxItem): vscode.TreeItem {
    return element;
  }

  async getChildren(element?: InboxItem): Promise<InboxItem[]> {
    // Child level: show the full body text wrapped into lines
    if (element instanceof CaptureTreeItem) {
      const fullText = element.capture.transcript ?? element.capture.rawContent;
      return wrapText(fullText, 80).map(line => new CaptureBodyItem(line));
    }

    // Root level: list captures
    const captures = await this.captureClient.listCaptures();
    return captures.map((item) => new CaptureTreeItem(item));
  }
}

function wrapText(text: string, maxLen: number): string[] {
  const lines: string[] = [];
  for (const paragraph of text.split('\n')) {
    if (paragraph.trim() === '') { continue; }
    const words = paragraph.split(/\s+/);
    let current = '';
    for (const word of words) {
      if (current.length + word.length + 1 > maxLen && current.length > 0) {
        lines.push(current);
        current = word;
      } else {
        current = current ? `${current} ${word}` : word;
      }
    }
    if (current) { lines.push(current); }
  }
  return lines.length > 0 ? lines : [text];
}
