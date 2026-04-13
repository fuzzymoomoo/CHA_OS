# CHA_OS

![CHA_OS logo](logo.png)

CHA_OS is an ADHD-first personal operating system for reducing executive friction.

Its job is simple: when a thought appears, it should land somewhere trusted, stay understandable, and become usable without disappearing into a pile of disconnected notes.

CHA_OS is local-first by default. Runtime state lives on your machine. The public repository is intentionally sanitized and does not include real captures, tokens, databases, or personal audio.

## What CHA_OS includes

- **CHA_OS Hub**
  A VS Code extension shell with a home surface, inbox review, task and shopping views, notes, and Chronos calendar access.
- **CHA_OS Capture**
  A Python FastAPI service that stores captures and materialized objects in SQLite.
- **CHA_OS Brain**
  A Python FastAPI service that classifies captures and suggests structured outputs.
- **CHA_OS Contracts**
  Shared starter schemas and DTO notes.

## Capture modes

- **Voice Mode**
  Short push-to-talk dictation.
- **Meeting Mode**
  Dual-channel meeting capture and analysis.
- **Listen Mode**
  Manual start/stop running session for stream-of-consciousness shopping and task capture.

## What works now

- Quick text capture from VS Code
- CHA_OS Home dashboard with offline-safe loading
- Inbox Review as the review-before-commit surface
- Task, shopping, and note creation from classified captures
- Listen Mode session capture into Inbox Review
- Shopping dedupe for repeated unchecked items
- Task and shopping provenance linking back to source captures
- Local SQLite storage in `data/dev/chaos.db`
- Optional MemPalace-backed continuity and related-memory retrieval

## Local-first and privacy

CHA_OS is designed around trust:

- live runtime data stays under `data/dev/`
- `data/dev/` is intentionally ignored from version control
- the public repo keeps only `.gitkeep` placeholders for runtime folders
- safe sample config files live under `data/examples/`

Use the sample files in `data/examples/` as references for local setup:

- `data/examples/brain_settings.sample.json`
- `data/examples/email_config.sample.json`
- `data/examples/google_token.sample.json`

Do not commit real personal data, captured audio, databases, tokens, or MemPalace materialization state.

## Workspace layout

```text
CHA_OS/
|-- apps/
|   |-- chaos-hub/
|   |-- chaos-capture/
|   `-- chaos-brain/
|-- packages/
|   `-- chaos-contracts/
|-- data/
|   |-- dev/
|   `-- examples/
|-- docs/
|-- scripts/
`-- .vscode/
```

## Quick start

### 1. Start the capture service

```bash
cd apps/chaos-capture
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
python -m chaos_capture.main
```

Optional tray services from the same environment:

```bash
chaos-voice
chaos-listen
```

### 2. Start the brain service

```bash
cd apps/chaos-brain
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
python -m chaos_brain.main
```

### 3. Compile and launch the hub

```bash
cd apps/chaos-hub
npm install --include=dev
npm run compile
```

Then open the workspace in VS Code and launch **Run CHA_OS Hub** from **Run and Debug**.

Default local service URLs:

- Capture: `http://127.0.0.1:8765`
- Brain: `http://127.0.0.1:8766`

Relevant VS Code settings:

- `chaos.captureServiceBaseUrl`
- `chaos.brainServiceBaseUrl`

## Suggested first run

1. Run `CHA_OS: Quick Capture`
2. Open `CHA_OS Home`
3. Review the new item in `Inbox Review`
4. Accept a task or shopping item
5. Confirm the source capture is preserved and the dashboard updates

## Optional MemPalace layer

CHA_OS works without MemPalace.

When enabled, MemPalace acts as an optional continuity layer for:

- daily review wake-up context
- resurfacing forgotten but relevant captures
- related-memory recall for ongoing work
- better continuity across longer-running personal operating loops

That memory layer is intentionally secondary to the core product. CHA_OS remains usable even when memory integration is unavailable.

## What is next

- stronger local and hosted model routing
- richer task workbench and edit flows
- better daily review and next-action loops
- reminder and automation handoff workflows
- screenshots and GitHub page polish

## License

CHA_OS is licensed under the GNU Affero General Public License v3.0. See [LICENSE](LICENSE).
