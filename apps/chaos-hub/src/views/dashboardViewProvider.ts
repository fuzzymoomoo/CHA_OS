import { BaseProvider } from './baseProvider';
import { AiRouterClient } from '../services/aiRouterClient';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { SimpleTreeItem } from './treeItems';

export class DashboardViewProvider extends BaseProvider<SimpleTreeItem> {
  constructor(
    private readonly captureClient: CaptureServiceClient,
    private readonly brainClient: AiRouterClient,
  ) {
    super();
  }

  getTreeItem(element: SimpleTreeItem) {
    return element;
  }

  async getChildren(): Promise<SimpleTreeItem[]> {
    const summary = await this.captureClient.getDashboard();

    let aiLabel = 'AI: offline';
    let aiIcon = 'circle-slash';
    try {
      const providers = await this.brainClient.getProviders();
      if (providers.active) {
        const friendly: Record<string, string> = {
          'chatgpt-claw': 'ChatGPT',
          'openai-api': 'OpenAI',
          'local-llm': 'Ollama',
          'claude-cli': 'Claude',
          'heuristic': 'Keywords only',
        };
        aiLabel = `AI: ${friendly[providers.active] ?? providers.active}`;
        aiIcon = providers.active === 'heuristic' ? 'symbol-keyword' : 'sparkle';
      }
    } catch {
      // Brain service might be down
    }

    return [
      new SimpleTreeItem(aiLabel, `${aiIcon === 'sparkle' ? 'real AI' : 'fallback'}`, aiIcon),
      new SimpleTreeItem(
        `Inbox of Doom`,
        `${summary.inboxCount} items`,
        'inbox',
        { command: 'chaos.inbox.focus', title: 'Open Inbox' }
      ),
      new SimpleTreeItem(
        `Tiny Wins`,
        `${summary.taskCount} open`,
        'checklist',
        { command: 'chaos.tasks.focus', title: 'Open Tasks' }
      ),
      new SimpleTreeItem(
        `Shopping`,
        `${summary.shoppingCount} to buy`,
        'shopping-cart',
        { command: 'chaos.shopping.focus', title: 'Open Shopping' }
      ),
      new SimpleTreeItem(
        'Latest capture',
        summary.recentCapturePreview ?? 'Nothing yet',
        'comment',
        { command: 'chaos.inbox.focus', title: 'Open Inbox' }
      ),
    ];
  }
}
