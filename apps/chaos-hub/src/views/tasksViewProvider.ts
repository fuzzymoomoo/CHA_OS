import { BaseProvider } from './baseProvider';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { TaskTreeItem } from './treeItems';

export class TasksViewProvider extends BaseProvider<TaskTreeItem> {
  constructor(private readonly captureClient: CaptureServiceClient) {
    super();
  }

  getTreeItem(element: TaskTreeItem) {
    return element;
  }

  async getChildren(): Promise<TaskTreeItem[]> {
    const tasks = await this.captureClient.listTasks();
    return tasks.map((task) => {
      const item = new TaskTreeItem(task);
      item.command = {
        command: 'chaos.openTaskWorkbench',
        title: 'Open Task Workbench',
        arguments: [task.id],
      };
      return item;
    });
  }
}
