import { BaseProvider } from './baseProvider';
import { CaptureServiceClient } from '../services/captureServiceClient';
import { NoteTreeItem } from './treeItems';

export class NotesViewProvider extends BaseProvider<NoteTreeItem> {
  constructor(private readonly captureClient: CaptureServiceClient) {
    super();
  }

  getTreeItem(element: NoteTreeItem) {
    return element;
  }

  async getChildren(): Promise<NoteTreeItem[]> {
    const notes = await this.captureClient.listNotes();
    return notes.map((note) => new NoteTreeItem(note));
  }
}
