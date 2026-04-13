# Architecture

CHA_OS is split into a local-first product shell plus two Python services.

## Core subsystems

### CHA_OS Hub

The hub is a VS Code extension that owns the user-facing surfaces:

- CHA_OS Home
- Inbox Review
- task, shopping, and note views
- Chronos calendar access
- task workbench and command entry points

The hub should stay thin. It renders state, routes user actions, and delegates storage and classification to the services.

### CHA_OS Capture

The capture service is the local storage and ingest boundary.

It is responsible for:

- receiving text, voice, meeting, and listen captures
- storing captures and materialized objects in SQLite
- exposing task, shopping, note, dashboard, and calendar APIs
- preserving provenance back to the originating capture

Capture-adjacent tray services sit beside the API layer:

- Voice Mode for short push-to-talk dictation
- Meeting Mode for longer dual-channel sessions
- Listen Mode for manual start/stop stream-of-consciousness capture that lands in Inbox Review

### CHA_OS Brain

The brain service is the classification and recommendation layer.

It is responsible for:

- classifying raw captures into tasks, shopping, notes, or mixed outputs
- generating next-action and daily-review guidance
- applying source-aware rules such as Listen Mode extraction behavior
- brokering optional memory retrieval

## Storage model

CHA_OS is local-first by default.

- operational data lives in SQLite
- runtime state and personal artifacts live under `data/dev/`
- public-safe sample files live under `data/examples/`

The repo should never rely on committed live user data to bootstrap.

## Optional memory layer

MemPalace is an optional subsystem, not the core database of record.

When enabled, it acts as a continuity and retrieval layer for:

- wake-up context
- related memory
- daily review enrichment
- longer-running personal operating loops

If MemPalace is unavailable, CHA_OS should still function normally.

## Flow

1. A user captures text, voice, a meeting, or a Listen Mode session.
2. The capture service stores the raw capture artifact locally.
3. The hub refreshes visible surfaces.
4. The brain service classifies the capture with source-aware rules.
5. The user reviews suggestions before accepting them into durable tasks, shopping items, or notes.
6. Optional memory retrieval can enrich later review and planning loops.
