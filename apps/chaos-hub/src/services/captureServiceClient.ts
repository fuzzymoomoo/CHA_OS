import { CaptureItem, DashboardSummary, NoteItem, ShoppingItem, TaskDuplicateCandidate, TaskItem } from '../models/types';
import { SettingsService } from './settingsService';
import { httpJson } from './http';

export class CaptureServiceClient {
  constructor(private readonly settings: SettingsService) {}

  async ingestText(text: string): Promise<CaptureItem> {
    return httpJson<CaptureItem>(`${this.settings.captureServiceBaseUrl}/api/ingest/text`, {
      method: 'POST',
      body: JSON.stringify({ text })
    });
  }

  async listCaptures(limit = 50): Promise<CaptureItem[]> {
    return httpJson<CaptureItem[]>(`${this.settings.captureServiceBaseUrl}/api/captures?limit=${limit}`);
  }

  async getCapture(captureId: string): Promise<CaptureItem> {
    return httpJson<CaptureItem>(`${this.settings.captureServiceBaseUrl}/api/captures/${captureId}`);
  }

  async updateClassification(captureId: string, payload: { aiType: string; aiConfidence: number; aiSummary: string; status: string }): Promise<CaptureItem> {
    return httpJson<CaptureItem>(`${this.settings.captureServiceBaseUrl}/api/captures/${captureId}/classification`, {
      method: 'PATCH',
      body: JSON.stringify(payload)
    });
  }

  async listTasks(): Promise<TaskItem[]> {
    return httpJson<TaskItem[]>(`${this.settings.captureServiceBaseUrl}/api/tasks`);
  }

  async getTask(taskId: string): Promise<TaskItem> {
    return httpJson<TaskItem>(`${this.settings.captureServiceBaseUrl}/api/tasks/${taskId}`);
  }

  async createTask(payload: { title: string; notes?: string | null; sourceCaptureId?: string | null; dueHint?: string | null }): Promise<TaskItem> {
    return httpJson<TaskItem>(`${this.settings.captureServiceBaseUrl}/api/tasks`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async getTaskDuplicateCandidates(taskId: string, options?: { soft?: boolean; limit?: number }): Promise<TaskDuplicateCandidate[]> {
    const search = new URLSearchParams();
    if (options?.soft) {
      search.set('soft', 'true');
    }
    if (options?.limit) {
      search.set('limit', String(options.limit));
    }
    const suffix = search.size > 0 ? `?${search.toString()}` : '';
    return httpJson<TaskDuplicateCandidate[]>(`${this.settings.captureServiceBaseUrl}/api/tasks/${taskId}/duplicate-candidates${suffix}`);
  }

  async consolidateTasks(payload: { targetTaskId: string; mergedTaskIds: string[] }): Promise<TaskItem> {
    return httpJson<TaskItem>(`${this.settings.captureServiceBaseUrl}/api/tasks/consolidate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async listShoppingItems(): Promise<ShoppingItem[]> {
    return httpJson<ShoppingItem[]>(`${this.settings.captureServiceBaseUrl}/api/shopping-items`);
  }

  async getShoppingItem(itemId: string): Promise<ShoppingItem> {
    return httpJson<ShoppingItem>(`${this.settings.captureServiceBaseUrl}/api/shopping-items/${itemId}`);
  }

  async createShoppingItem(payload: { name: string; quantity?: string | null; store?: string | null; notes?: string | null; sourceCaptureId?: string | null }): Promise<ShoppingItem> {
    return httpJson<ShoppingItem>(`${this.settings.captureServiceBaseUrl}/api/shopping-items`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async listNotes(): Promise<NoteItem[]> {
    return httpJson<NoteItem[]>(`${this.settings.captureServiceBaseUrl}/api/notes`);
  }

  async getNote(noteId: string): Promise<NoteItem> {
    return httpJson<NoteItem>(`${this.settings.captureServiceBaseUrl}/api/notes/${noteId}`);
  }

  async createNote(payload: { title: string; content: string; sourceCaptureId?: string | null }): Promise<NoteItem> {
    return httpJson<NoteItem>(`${this.settings.captureServiceBaseUrl}/api/notes`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async getDashboard(): Promise<DashboardSummary> {
    return httpJson<DashboardSummary>(`${this.settings.captureServiceBaseUrl}/api/dashboard`);
  }

  async archiveCapture(captureId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/captures/${captureId}/archive`, { method: 'POST' });
  }

  async deleteCapture(captureId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/captures/${captureId}`, { method: 'DELETE' });
  }

  async completeTask(taskId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/tasks/${taskId}/complete`, { method: 'POST' });
  }

  async deleteTask(taskId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/tasks/${taskId}`, { method: 'DELETE' });
  }

  async toggleShoppingItem(itemId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/shopping-items/${itemId}/toggle`, { method: 'POST' });
  }

  async deleteShoppingItem(itemId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/shopping-items/${itemId}`, { method: 'DELETE' });
  }

  async deleteNote(noteId: string): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/notes/${noteId}`, { method: 'DELETE' });
  }

  async startMeeting(title: string, speaker: string): Promise<{ meeting_id: string; capture_id: string; system_audio: boolean }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/meetings/start`, {
      method: 'POST',
      body: JSON.stringify({ title, speaker }),
    });
  }

  async stopMeeting(meetingId: string): Promise<{
    meeting_id: string; capture_id: string;
    mic_transcript: string | null; sys_transcript: string | null;
  }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/meetings/${meetingId}/stop`, { method: 'POST' });
  }

  async getEmailStatus(): Promise<{
    configured: boolean; enabled: boolean; username: string | null;
    poll_interval_minutes: number; running: boolean;
    last_poll: string | null; last_count: number;
  }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/email/status`);
  }

  async configureEmail(payload: { username: string; app_password: string; poll_interval_minutes: number; enabled: boolean; allowed_senders: string[] }): Promise<{ ok: boolean; message: string }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/email/configure`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async updateEmailFilters(payload: { allowed_senders: string[]; poll_interval_minutes?: number; enabled?: boolean }): Promise<{ ok: boolean; message: string }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/email/configure`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  }

  async pollEmailNow(): Promise<{ ok: boolean; new_captures: number }> {
    return httpJson(`${this.settings.captureServiceBaseUrl}/api/email/poll`, { method: 'POST' });
  }

  async removeEmailConfig(): Promise<void> {
    await httpJson(`${this.settings.captureServiceBaseUrl}/api/email/configure`, { method: 'DELETE' });
  }

}
