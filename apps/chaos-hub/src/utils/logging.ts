import * as vscode from 'vscode';

let output: vscode.OutputChannel | undefined;

export function getOutput(): vscode.OutputChannel {
  if (!output) {
    output = vscode.window.createOutputChannel('CHA_OS');
  }
  return output as vscode.OutputChannel;
}

export function log(message: string): void {
  getOutput().appendLine(message);
}
