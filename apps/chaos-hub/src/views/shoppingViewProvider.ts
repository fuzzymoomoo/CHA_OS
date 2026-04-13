import { BaseProvider } from './baseProvider';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { ShoppingTreeItem } from './treeItems';

export class ShoppingViewProvider extends BaseProvider<ShoppingTreeItem> {
  constructor(private readonly captureClient: CaptureServiceClient) {
    super();
  }

  getTreeItem(element: ShoppingTreeItem) {
    return element;
  }

  async getChildren(): Promise<ShoppingTreeItem[]> {
    const items = await this.captureClient.listShoppingItems();
    return items.map((item) => new ShoppingTreeItem(item));
  }
}
