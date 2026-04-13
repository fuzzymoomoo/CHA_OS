import { CaptureItem } from '../models/types';

export function buildTaskNotes(
  capture: Pick<CaptureItem, 'rawContent' | 'transcript' | 'aiSummary'>,
  summary: string | null | undefined,
  suggestedNotes: string | null | undefined,
): string {
  const excerpt = buildSourceExcerpt(capture);
  const parts = [suggestedNotes?.trim(), summary?.trim(), excerpt].filter(Boolean);
  return parts.join('\n\n');
}

function buildSourceExcerpt(capture: Pick<CaptureItem, 'rawContent' | 'transcript' | 'aiSummary'>): string {
  const source = capture.transcript || capture.rawContent || capture.aiSummary || '';
  const trimmed = source.trim().replace(/\s+/g, ' ');
  if (!trimmed) {
    return 'Source capture: (no source text available)';
  }
  const excerpt = trimmed.length > 220 ? `${trimmed.slice(0, 217)}...` : trimmed;
  return `Source capture: ${excerpt}`;
}
