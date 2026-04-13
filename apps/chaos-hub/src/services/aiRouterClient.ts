import { ClassificationResult, MemoryHealth, MemoryHit, NextActionResult, TaskDedupeSuggestion, TaskItem } from '../models/types';
import { SettingsService } from './settingsService';
import { httpJson } from './http';

export interface ProviderStatus {
  active: string | null;
  available: string[];
}

export class AiRouterClient {
  constructor(private readonly settings: SettingsService) {}

  async classifyCapture(captureId: string, text: string, sourceType?: string | null): Promise<ClassificationResult> {
    return httpJson<ClassificationResult>(`${this.settings.brainServiceBaseUrl}/api/classify`, {
      method: 'POST',
      body: JSON.stringify({ captureId, text, sourceType })
    });
  }

  async runDailyReview(payload: { captures: string[]; tasks: string[] }): Promise<{ summary: string; topThree: string[] }> {
    return httpJson<{ summary: string; topThree: string[] }>(`${this.settings.brainServiceBaseUrl}/api/review/daily`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async getNextAction(tasks: string[]): Promise<NextActionResult> {
    return httpJson<NextActionResult>(`${this.settings.brainServiceBaseUrl}/api/next-action`, {
      method: 'POST',
      body: JSON.stringify({ tasks })
    });
  }

  async getMemoryHealth(): Promise<MemoryHealth> {
    return httpJson<MemoryHealth>(`${this.settings.brainServiceBaseUrl}/api/memory/health`);
  }

  async reviewTaskDuplicates(payload: { focusTask: TaskItem; candidates: TaskItem[] }): Promise<TaskDedupeSuggestion[]> {
    return httpJson<TaskDedupeSuggestion[]>(`${this.settings.brainServiceBaseUrl}/api/tasks/dedupe-review`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async wakeUpMemory(payload: { topic?: string; seeds?: string[]; limit?: number }): Promise<MemoryHit[]> {
    return httpJson<MemoryHit[]>(`${this.settings.brainServiceBaseUrl}/api/memory/wake-up`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async getRelatedMemory(payload: { query: string; room?: string; limit?: number }): Promise<MemoryHit[]> {
    return httpJson<MemoryHit[]>(`${this.settings.brainServiceBaseUrl}/api/memory/related`, {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  }

  async getProviders(): Promise<ProviderStatus> {
    return httpJson<ProviderStatus>(`${this.settings.brainServiceBaseUrl}/api/providers`);
  }

  async getSettingsData(): Promise<{
    models: Array<{ name: string; size: number; parameter_size: string; family: string }>;
    config: { provider_priority: string[]; local_llm_model: string; local_llm_url: string; claude_enabled: boolean };
    providers: ProviderStatus;
  }> {
    const [models, config, providers] = await Promise.all([
      httpJson<Array<{ name: string; size: number; parameter_size: string; family: string }>>(
        `${this.settings.brainServiceBaseUrl}/api/settings/ollama-models`
      ),
      httpJson<{ provider_priority: string[]; local_llm_model: string; local_llm_url: string; claude_enabled: boolean }>(
        `${this.settings.brainServiceBaseUrl}/api/settings/provider-config`
      ),
      this.getProviders(),
    ]);
    return { models, config, providers };
  }

  async analyzeMeeting(payload: {
    title: string; speaker: string;
    mic_transcript: string; sys_transcript: string;
  }): Promise<{
    summary: string;
    tasks: Array<{ title: string; dueHint?: string | null; notes?: string | null }>;
    shoppingItems: Array<{ name: string; quantity?: string | null; store?: string | null }>;
    notes: Array<{ title: string; content: string }>;
    fullTranscript: string;
  }> {
    return httpJson(`${this.settings.brainServiceBaseUrl}/api/meetings/analyze`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  }

  async updateProviderConfig(config: {
    provider_priority: string[];
    local_llm_model: string;
    local_llm_url: string;
    claude_enabled: boolean;
  }): Promise<void> {
    await httpJson(`${this.settings.brainServiceBaseUrl}/api/settings/provider-config`, {
      method: 'PUT',
      body: JSON.stringify(config),
    });
  }
}
