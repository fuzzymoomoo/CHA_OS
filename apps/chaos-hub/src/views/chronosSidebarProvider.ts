import * as vscode from 'vscode';
import { CalendarEvent, CalendarService } from '../services/calendarService';

function fmtTime(d: Date): string {
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

class EventItem extends vscode.TreeItem {
  constructor(event: CalendarEvent) {
    const timeStr = event.isAllDay ? 'All day' : fmtTime(event.start);
    super(`${timeStr}  ${event.title}`, vscode.TreeItemCollapsibleState.None);
    this.description = event.location;
    this.tooltip = [event.title, event.location, event.description].filter(Boolean).join('\n');
    this.iconPath = event.source === 'google'
      ? new vscode.ThemeIcon('calendar', new vscode.ThemeColor('charts.blue'))
      : new vscode.ThemeIcon('mail', new vscode.ThemeColor('charts.purple'));
  }
}

class HintItem extends vscode.TreeItem {
  constructor(label: string, icon: string, command?: vscode.Command) {
    super(label, vscode.TreeItemCollapsibleState.None);
    this.iconPath = new vscode.ThemeIcon(icon);
    if (command) {
      this.command = command;
    }
  }
}

export class ChronosSidebarProvider implements vscode.TreeDataProvider<vscode.TreeItem> {
  private readonly onDidChangeEmitter = new vscode.EventEmitter<void>();
  readonly onDidChangeTreeData = this.onDidChangeEmitter.event;

  private events: CalendarEvent[] = [];
  private lastFetch = 0;

  constructor(private readonly calendarService: CalendarService) {}

  refresh(): void {
    this.lastFetch = 0;
    this.onDidChangeEmitter.fire();
  }

  getTreeItem(item: vscode.TreeItem): vscode.TreeItem {
    return item;
  }

  async getChildren(): Promise<vscode.TreeItem[]> {
    const openBtn = new HintItem('Open Chronos', 'calendar', {
      command: 'chaos.openChronos',
      title: 'Open Chronos',
    });

    const [googleOk, msOk] = await Promise.all([
      this.calendarService.isGoogleConnected(),
      this.calendarService.isMicrosoftConnected(),
    ]);

    if (!googleOk && !msOk) {
      return [
        openBtn,
        new HintItem('Connect calendars in Chronos ->', 'info'),
      ];
    }

    if (Date.now() - this.lastFetch > 5 * 60_000) {
      const [google, ms] = await Promise.allSettled([
        googleOk ? this.calendarService.getTodayGoogleEvents() : Promise.resolve([]),
        msOk ? this.calendarService.getTodayMicrosoftEvents() : Promise.resolve([]),
      ]);

      this.events = [
        ...(google.status === 'fulfilled' ? google.value : []),
        ...(ms.status === 'fulfilled' ? ms.value : []),
      ].sort((a, b) => {
        if (a.isAllDay !== b.isAllDay) {
          return a.isAllDay ? -1 : 1;
        }
        return a.start.getTime() - b.start.getTime();
      });
      this.lastFetch = Date.now();
    }

    if (this.events.length === 0) {
      return [openBtn, new HintItem('No events today', 'check')];
    }

    return [openBtn, ...this.events.map((event) => new EventItem(event))];
  }
}
