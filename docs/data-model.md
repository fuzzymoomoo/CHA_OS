# Data model

## Capture item

- `id`
- `created_at`
- `source_type`
- `raw_content`
- `transcript`
- `status`
- `ai_type`
- `ai_confidence`
- `ai_summary`
- `tags_json`
- `linked_project_id`

Typical `source_type` values include `text`, `voice`, `meeting`, `email`, and `listen`.

## Task

- `id`
- `created_at`
- `title`
- `notes`
- `status`
- `source_capture_id`
- `source_capture_ids`
- `due_hint`
- `priority`

Tasks keep one primary source capture plus multi-source provenance when duplicates are merged.

## Shopping item

- `id`
- `created_at`
- `name`
- `quantity`
- `store`
- `notes`
- `checked`
- `source_capture_id`
- `source_capture_ids`

Unchecked duplicate shopping items merge rather than multiplying rows, while still preserving source provenance.

## Note

- `id`
- `created_at`
- `title`
- `content`
- `source_capture_id`

## Runtime stores

- SQLite is the canonical operational store.
- `data/dev/` is for local runtime state only.
- `data/examples/` holds public-safe sample setup files.
