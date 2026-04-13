export interface CaptureItem {
  id: string;
  createdAt: string;
  sourceType: string;
  rawContent: string;
  transcript: string;
  status: string;
  aiType: string | null;
  aiConfidence: number | null;
  aiSummary: string | null;
  tags: string[];
  linkedProjectId: string | null;
}

export interface TaskItem {
  id: string;
  createdAt: string;
  title: string;
  notes: string | null;
  status: string;
  dueHint: string | null;
  priority: string | null;
  sourceCaptureId: string | null;
  sourceCaptureIds: string[];
}

export interface TaskDuplicateCandidate {
  task: TaskItem;
  score: number;
  reason: string;
}

export interface ShoppingItem {
  id: string;
  createdAt: string;
  name: string;
  quantity: string | null;
  store: string | null;
  notes: string | null;
  checked: boolean;
  sourceCaptureId: string | null;
  sourceCaptureIds: string[];
}

export interface NoteItem {
  id: string;
  createdAt: string;
  title: string;
  content: string;
  sourceCaptureId: string | null;
}

export interface DashboardSummary {
  inboxCount: number;
  taskCount: number;
  shoppingCount: number;
  recentCapturePreview: string | null;
}

export interface ClassificationResult {
  captureId: string;
  classification: string;
  confidence: number;
  summary: string;
  suggestedTasks: Array<{ title: string; dueHint?: string | null; notes?: string | null }>;
  suggestedShoppingItems: Array<{ name: string; quantity?: string | null; store?: string | null; notes?: string | null }>;
  suggestedNotes: Array<{ title: string; content: string }>;
}

export interface MemoryHit {
  room: string;
  source: string;
  score: number | null;
  excerpt: string;
}

export interface MemoryHealth {
  ok: boolean;
  enabled: boolean;
  cli_available: boolean;
  indexed: boolean;
  palace_path: string;
  last_indexed_at?: string | null;
  warning?: string | null;
}

export interface NextActionResult {
  nextAction: string | null;
  reason: string | null;
}

export interface TaskDedupeSuggestion {
  taskId: string;
  confidence: number;
  reason: string;
}
