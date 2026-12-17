# Life Vault Schema Reference

This reference is for modifying the helper or implementing a host adapter.

## Storage Layout

```text
vault/
  config.json
  index.sqlite
  records/
    lv_<timestamp>_<token>.json
  assets/
    <record-id>/
      evidence files
```

## Config

```json
{
  "version": 1,
  "defaultLocale": "en",
  "defaultAccessScope": "private-only",
  "confirmationPolicy": "silent_for_explicit_alias",
  "onboarding": {
    "completed": false,
    "requiresAliasConfirmation": true,
    "requiresBudgetConfirmation": true
  },
  "languagePreference": {
    "followUserMessage": true,
    "persistOnlyOnExplicitRequest": true
  },
  "retrievalPolicy": {
    "naturalQueriesRequireSpecialCommand": false,
    "preferStructuredFacts": true,
    "fallbackToExtractedText": true,
    "groupChatRequiresRequesterScope": true,
    "maxDefaultAnswerRecords": 3
  },
  "enrichmentPolicy": {
    "owner": "agent",
    "autoEnrich": false,
    "maxEvidenceBytes": 20971520,
    "autoEnrichPdfMaxPages": 5,
    "pdfNativeTextMaxChars": 80000,
    "llmInputMaxChars": 30000,
    "maxRenderedTiles": 20,
    "maxModelCallsPerEvidence": 20
  },
  "captureAliases": [],
  "languagePacks": {
    "en": [
      { "text": "save to vault", "mode": "prefix", "intent": "life_vault.capture" }
    ]
  }
}
```

`captureAliases` is user or tenant config. Language packs should stay low-conflict. Persistent locale or alias changes require explicit user intent.

## Record

```json
{
  "id": "lv_20260704T100000Z_ab12cd34",
  "title": "Kitchen bulb socket E27 warm white",
  "category": "home.lighting",
  "facts": {
    "raw_text": "Kitchen bulb socket E27 warm white 2700K",
    "socket": "E27",
    "color_temperature": "2700K"
  },
  "source": {
    "type": "user_text",
    "locale": "en",
    "messageId": null,
    "capturedAt": "2026-07-04T10:00:00Z",
    "alias": "remember"
  },
  "evidence": [],
  "enrichments": [
    {
      "id": "enr_20260704T100100Z_cd34ef56",
      "type": "evidence_extraction",
      "status": "active",
      "createdAt": "2026-07-04T10:01:00Z",
      "extractor": { "name": "host-vision-adapter" },
      "confidence": "medium",
      "sourceEvidence": {
        "path": "vault/assets/lv_20260704T100000Z_ab12cd34/photo.jpg",
        "originalPath": "/path/to/photo.jpg",
        "sha256": "abc123",
        "type": "file"
      },
      "extractedText": "Example LED bulb E27 9 W 2700 K",
      "summary": "Example LED bulb: E27, 9 W, 2700 K.",
      "displaySummary": "Example LED bulb: E27, 9 W, 2700 K.",
      "summarySource": "model",
      "documentKindSuggestion": "product_label",
      "extractedFacts": {
        "socket": "E27",
        "power": "9 W",
        "colorTemperature": "2700 K"
      }
    }
  ],
  "confidence": "medium",
  "tags": ["kitchen", "bulb", "E27", "2700K"],
  "validity": { "expires": false },
  "accessScope": "private-only",
  "history": []
}
```

## Facts-First Base

`facts`, `tags`, active `enrichments[].extractedFacts`, `extractedText`, and original evidence are the base. They are useful even when no mature typed schema exists.

Use `documentEnvelope`, `receipt-v1`, itinerary drafts, warranty drafts, or provider parsers only as derived surfaces. They should not be required before saving, searching, or answering.

Enrichment summaries are display metadata. A host extractor may provide `displaySummary` from the same model/OCR pass and the helper stores it as active `summary` with `summarySource = "model"`. Deterministic summaries are appropriate as fallback, legacy backfill, cache reuse, or mature-parser renderers. Retrieval and answers should still prefer structured facts and active extracted text.

`documentKindSuggestion` is a candidate signal, not a formal parser promotion. Hosts may use it to propose future parser/document-family support, but it should not silently change durable schema rules across users.

## Document Envelope

Formal documents may use a `document-v1` envelope under `extractedFacts.documentEnvelope`:

```json
{
  "schemaVersion": "document-v1",
  "document": {
    "kind": "travel_itinerary",
    "title": "Example rail itinerary",
    "issueDate": "2026-08-01",
    "currency": "USD"
  },
  "parties": [
    { "role": "provider", "name": "Example Rail" }
  ],
  "events": [
    {
      "type": "rail_segment",
      "from": "Origin Station",
      "to": "Destination Station",
      "startsAt": "2026-08-01T09:30"
    }
  ],
  "amounts": [
    { "type": "fare", "amount": "42.00", "currency": "USD" }
  ],
  "identifiers": [
    { "type": "booking_reference", "value": "ABC123" }
  ],
  "observations": [
    { "key": "seat", "value": "12A" }
  ],
  "typed": {
    "travelItineraryDraft": {
      "provider": "Example Rail",
      "bookingReference": "ABC123"
    }
  }
}
```

When a formal document family appears for the first time, fill stable envelope fields and keep uncertain fields in `observations[]` or a typed draft. When an object/spec family appears, keep it in lightweight `facts`, tags, active enrichments, and extracted text until repeated examples justify a typed view.

## SQLite Index

The helper stores durable JSON records and mirrors searchable fields into SQLite:

- `records`: metadata plus JSON fields
- `record_fts`: FTS5 over title, category, tags, and search text

SQLite can be rebuilt from `records/`. Active enrichments are indexed; superseded enrichments remain in JSON history but are not the default answer surface.

Evidence may be appended after the original capture when a host adapter resolves a prompt-first session such as `remember ticket -> PDF`. The append operation should copy the file into the existing record's `assets/<record-id>/` directory, skip evidence whose sha is already present, add a history entry with `field = "evidence"`, update `updatedAt`, and rebuild the search index. Appending evidence is a merge into the existing user intent, not a new capture.

## Compatibility Contract

Schema and index changes should preserve this user-facing loop:

```text
explicit capture -> evidence stored -> active enrichment -> useful facts -> natural search / answer
```

Search helpers should tolerate natural question words, mixed-language text, punctuation differences, and common date variants. Strong constraints such as dates, long identifiers, and brand/provider names should rank above generic category words.

Host routers should trigger Life Vault search for natural questions about previously saved private facts and documents. Retrieval routing is distinct from capture aliases.

For prompt-first capture followed by evidence, host adapters should call `life_vault.py attach-evidence` before enrichment so the evidence-backed enrichment is written to the same record the user already saw saved.
