import { BaseProvider } from './baseProvider';
import { SimpleTreeItem } from './treeItems';

export class ProjectsViewProvider extends BaseProvider<SimpleTreeItem> {
  getTreeItem(element: SimpleTreeItem) {
    return element;
  }

  async getChildren(): Promise<SimpleTreeItem[]> {
    return [new SimpleTreeItem('No projects yet', 'Add after inbox flow feels good')];
  }
}
