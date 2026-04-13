import * as vscode from 'vscode';
import { quickCapture } from './commands/quickCapture';
import { processSelectedCapture } from './commands/processInbox';
import { createTaskFromCapture } from './commands/createTask';
import { createShoppingItemFromCapture } from './commands/createShoppingItem';
import { runDailyReview } from './commands/dailyReview';
import { reviewTaskDuplicates } from './commands/reviewTaskDuplicates';
import { AiRouterClient } from './services/aiRouterClient';
import { CaptureServiceClient } from './services/captureServiceClient';
import { SettingsService } from './services/settingsService';
import { HomeViewProvider } from './views/homeViewProvider';
import { InboxViewProvider } from './views/inboxViewProvider';
import { NotesViewProvider } from './views/notesViewProvider';
import { ShoppingViewProvider } from './views/shoppingViewProvider';
import { TasksViewProvider } from './views/tasksViewProvider';
import { EmailSettingsViewProvider } from './views/emailSettingsViewProvider';
import { MeetingViewProvider } from './views/meetingViewProvider';
import { SettingsViewProvider } from './views/settingsViewProvider';
import { InboxReviewPanel } from './views/inboxReviewPanel';
import { TaskWorkbenchPanel } from './views/taskWorkbenchPanel';
import { ChronosSidebarProvider } from './views/chronosSidebarProvider';
import { ChronosWindowProvider } from './views/chronosWindowProvider';
import { CalendarService } from './services/calendarService';
import { CaptureTreeItem, TaskTreeItem, ShoppingTreeItem, NoteTreeItem } from './views/treeItems';
import { log } from './utils/logging';

export function activate(context: vscode.ExtensionContext): void {
  const settings = new SettingsService();
  const captureClient = new CaptureServiceClient(settings);
  const brainClient = new AiRouterClient(settings);
  const calendarService = new CalendarService(context);

  const homeProvider = new HomeViewProvider(captureClient, brainClient, context.extensionUri);
  const inboxProvider = new InboxViewProvider(captureClient);
  const tasksProvider = new TasksViewProvider(captureClient);
  const shoppingProvider = new ShoppingViewProvider(captureClient);
  const notesProvider = new NotesViewProvider(captureClient);
  const inboxReviewPanel = new InboxReviewPanel(captureClient, brainClient);
  const taskWorkbenchPanel = new TaskWorkbenchPanel(captureClient, brainClient);
  const chronosSidebarProvider = new ChronosSidebarProvider(calendarService);
  const chronosWindow = new ChronosWindowProvider(context.extensionUri);

  const inboxTreeView = vscode.window.createTreeView('chaos.inbox', {
    treeDataProvider: inboxProvider,
    canSelectMany: true,
  });

  context.subscriptions.push(
    inboxTreeView,
    vscode.window.registerWebviewViewProvider('chaos.dashboard', homeProvider),
    vscode.window.registerTreeDataProvider('chaos.tasks', tasksProvider),
    vscode.window.registerTreeDataProvider('chaos.shopping', shoppingProvider),
    vscode.window.registerTreeDataProvider('chaos.notes', notesProvider),
    vscode.window.registerTreeDataProvider('chaos.chronos', chronosSidebarProvider),
  );

  const refreshAll = async (): Promise<void> => {
    await homeProvider.refresh();
    inboxProvider.refresh();
    tasksProvider.refresh();
    shoppingProvider.refresh();
    notesProvider.refresh();
    chronosSidebarProvider.refresh();
    chronosWindow.refresh();
  };

  context.subscriptions.push(
    vscode.commands.registerCommand('chaos.quickCapture', async () => quickCapture(captureClient)),
    vscode.commands.registerCommand('chaos.openHome', async () => {
      await vscode.commands.executeCommand('workbench.view.extension.chaos-sidebar');
      await homeProvider.refresh();
    }),
    vscode.commands.registerCommand('chaos.openInbox', async () => {
      await vscode.commands.executeCommand('workbench.view.extension.chaos-sidebar');
    }),
    vscode.commands.registerCommand('chaos.openInboxReview', async (captureIdOrItem?: string | CaptureTreeItem) => {
      const captureId = typeof captureIdOrItem === 'string'
        ? captureIdOrItem
        : captureIdOrItem instanceof CaptureTreeItem
          ? captureIdOrItem.capture.id
          : undefined;
      await inboxReviewPanel.show(captureId);
    }),
    vscode.commands.registerCommand('chaos.openTaskWorkbench', async (taskIdOrItem?: string | TaskTreeItem) => {
      const taskId = typeof taskIdOrItem === 'string'
        ? taskIdOrItem
        : taskIdOrItem instanceof TaskTreeItem
          ? taskIdOrItem.task.id
          : undefined;
      await taskWorkbenchPanel.show(taskId);
    }),
    vscode.commands.registerCommand('chaos.reviewTaskDuplicates', async (taskIdOrItem?: string | TaskTreeItem) => {
      await reviewTaskDuplicates(captureClient, brainClient, taskIdOrItem);
    }),
    vscode.commands.registerCommand('chaos.processSelectedCapture', async (item?: CaptureTreeItem) => {
      await processSelectedCapture(captureClient, brainClient, item);
    }),
    vscode.commands.registerCommand('chaos.createTaskFromCapture', async (item?: CaptureTreeItem) => {
      await createTaskFromCapture(captureClient, brainClient, item);
    }),
    vscode.commands.registerCommand('chaos.createShoppingItemFromCapture', async (item?: CaptureTreeItem) => {
      await createShoppingItemFromCapture(captureClient, brainClient, item);
    }),
    vscode.commands.registerCommand('chaos.runDailyReview', async () => runDailyReview(captureClient, brainClient)),
    vscode.commands.registerCommand('chaos.refreshAll', refreshAll),
    vscode.commands.registerCommand('chaos.openSettings', () => {
      const settingsView = new SettingsViewProvider(brainClient, context.extensionUri);
      void settingsView.show();
    }),
    vscode.commands.registerCommand('chaos.openEmailSettings', () => {
      const emailView = new EmailSettingsViewProvider(captureClient, context.extensionUri);
      void emailView.show();
    }),
    vscode.commands.registerCommand('chaos.startMeeting', () => {
      const meetingView = new MeetingViewProvider(captureClient, brainClient, context.extensionUri);
      void meetingView.show();
    }),

    vscode.commands.registerCommand('chaos.archiveCapture', async (item?: CaptureTreeItem) => {
      if (!item) { return; }
      await captureClient.archiveCapture(item.capture.id);
      await refreshAll();
    }),
    vscode.commands.registerCommand('chaos.deleteCapture', async (item?: CaptureTreeItem) => {
      if (!item) { return; }
      const confirm = await vscode.window.showWarningMessage(
        'Delete this capture?',
        { modal: true },
        'Delete',
      );
      if (confirm === 'Delete') {
        await captureClient.deleteCapture(item.capture.id);
        await refreshAll();
      }
    }),

    vscode.commands.registerCommand('chaos.completeTask', async (item?: TaskTreeItem) => {
      if (!item) { return; }
      await captureClient.completeTask(item.task.id);
      await refreshAll();
      void vscode.window.showInformationMessage(`Tiny win: ${item.task.title}`);
    }),
    vscode.commands.registerCommand('chaos.deleteTask', async (item?: TaskTreeItem) => {
      if (!item) { return; }
      const confirm = await vscode.window.showWarningMessage(
        `Delete "${item.task.title}"?`,
        { modal: true },
        'Delete',
      );
      if (confirm === 'Delete') {
        await captureClient.deleteTask(item.task.id);
        await refreshAll();
      }
    }),

    vscode.commands.registerCommand('chaos.toggleShoppingItem', async (item?: ShoppingTreeItem) => {
      if (!item) { return; }
      await captureClient.toggleShoppingItem(item.item.id);
      await refreshAll();
    }),
    vscode.commands.registerCommand('chaos.deleteShoppingItem', async (item?: ShoppingTreeItem) => {
      if (!item) { return; }
      await captureClient.deleteShoppingItem(item.item.id);
      await refreshAll();
    }),

    vscode.commands.registerCommand('chaos.openChronos', () => void chronosWindow.show()),
    vscode.commands.registerCommand('chaos.refreshChronos', () => {
      chronosSidebarProvider.refresh();
      chronosWindow.refresh();
    }),
    vscode.commands.registerCommand('chaos.connectGoogleCalendar', async () => {
      try {
        await calendarService.connectGoogle();
        chronosSidebarProvider.refresh();
        void vscode.window.showInformationMessage('Google Calendar connected!');
      } catch (err) {
        void vscode.window.showErrorMessage(`Google Calendar: ${err}`);
      }
    }),
    vscode.commands.registerCommand('chaos.connectOutlookCalendar', async () => {
      try {
        await calendarService.connectMicrosoft();
        chronosSidebarProvider.refresh();
        void vscode.window.showInformationMessage('Outlook Calendar connected!');
      } catch (err) {
        void vscode.window.showErrorMessage(`Outlook: ${err}`);
      }
    }),
    vscode.commands.registerCommand('chaos.disconnectGoogleCalendar', async () => {
      await calendarService.disconnectGoogle();
      chronosSidebarProvider.refresh();
    }),
    vscode.commands.registerCommand('chaos.disconnectOutlookCalendar', async () => {
      await calendarService.disconnectMicrosoft();
      chronosSidebarProvider.refresh();
    }),

    vscode.commands.registerCommand('chaos.deleteNote', async (item?: NoteTreeItem) => {
      if (!item) { return; }
      const confirm = await vscode.window.showWarningMessage(
        `Delete "${item.note.title}"?`,
        { modal: true },
        'Delete',
      );
      if (confirm === 'Delete') {
        await captureClient.deleteNote(item.note.id);
        await refreshAll();
      }
    }),

    vscode.commands.registerCommand('chaos.deleteSelectedCaptures', async () => {
      const selected = inboxTreeView.selection.filter(
        (item): item is CaptureTreeItem => item instanceof CaptureTreeItem,
      );
      if (selected.length === 0) {
        void vscode.window.showInformationMessage('Select one or more inbox items first (Ctrl+Click).');
        return;
      }
      const confirm = await vscode.window.showWarningMessage(
        `Delete ${selected.length} capture(s)?`,
        { modal: true },
        'Delete',
      );
      if (confirm !== 'Delete') {
        return;
      }
      await Promise.all(selected.map(item => captureClient.deleteCapture(item.capture.id)));
      await refreshAll();
    }),
  );

  void refreshAll().catch((error) => {
    log(`Initial refresh failed: ${error instanceof Error ? error.message : String(error)}`);
  });

  let lastInboxCount = -1;
  const pollTimer = setInterval(async () => {
    try {
      const summary = await captureClient.getDashboard();
      if (lastInboxCount >= 0 && summary.inboxCount > lastInboxCount) {
        log(`New captures detected (${lastInboxCount} -> ${summary.inboxCount})`);
        void refreshAll();
      }
      lastInboxCount = summary.inboxCount;
    } catch {
      // Service might be down. Keep the polling loop harmless.
    }
  }, 5000);
  context.subscriptions.push({ dispose: () => clearInterval(pollTimer) });

  void vscode.window.showInformationMessage('CHA_OS Hub activated. Welcome to the Inbox of Doom.');
}

export function deactivate(): void {
  // no-op
}
