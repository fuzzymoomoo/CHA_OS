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
