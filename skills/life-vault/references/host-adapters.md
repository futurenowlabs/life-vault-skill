# Optional Host Adapter Contract

Life Vault's reusable core is storage, provenance, correction history, enrichment write-back, and search. It has no built-in dependency on OCR, vision, LLMs, chat APIs, PDF renderers, Telegram, Discord, or Feishu/Lark.

Host systems may add capture routing, OCR, vision, LLM calls, PDF rendering, external delivery, and privacy enforcement as optional adapters.

## Ownership in 0.7.0-rc1

By default the current agent owns both extraction and the user reply. A capture-only
hook may store an original silently. Use intake.py begin to reuse it and obtain the
claim before reading. Never start a second reader when a claim is active.
Background mode is for hosts that already implement their own worker, recovery and
notification policy. Set enrichmentPolicy.owner to background and autoEnrich to true
only after configuring such a host. This package does not start a worker.
The low-level enrich command is for trusted integrations and manual maintenance;
it does not enforce the agent claim protocol.

## Adapter Responsibilities

1. Detect explicit capture intent according to user or tenant configuration.
2. Preserve supported evidence by calling the CLI `capture` command with local file paths.
3. Run OCR, vision, PDF rendering, or LLM extraction outside the skill core.
4. Record model usage and attribution according to the host's governance policy.
5. Call `life_vault.py enrich` with extracted text, structured facts, confidence, source evidence, and optional invocation metadata.
6. Search Life Vault for natural private-history questions.
7. Enforce requester and surface scope before returning private answers.

## File Attachment Adapter

Life Vault core accepts evidence as local file paths passed to `life_vault.py capture --evidence`. It does not download files from chat platforms by itself.

Platform adapters should normalize each upload into a local file before capture:

- Telegram: resolve `file_id` or media metadata, download through the bot/API, preserve original filename/MIME when available, then pass the local path.
- Discord: download the attachment URL before it expires or requires auth, preserve filename/MIME, then pass the local path.
- Feishu/Lark: exchange file tokens through the tenant/app API, download with the correct user/app scope, preserve filename/MIME, then pass the local path.
- Web or CLI: validate the supplied local path or uploaded temp file, then pass that path.

Adapters should also enforce platform-specific size limits, MIME/type allowlists, requester permissions, private-vs-shared surface policy, and duplicate-claim behavior before calling the core CLI. Once a local path is supplied, Life Vault stores the file under `assets/<record-id>/` and records path, original path, hash, size, and content type.

For prompt-first chat flows, preserve the existing text record. If the user first sends an explicit capture such as `remember ticket` and uploads the evidence shortly afterward, the adapter should call `life_vault.py attach-evidence --record-id <id> --evidence <path>` and then enrich the updated record. Do not call `capture` a second time for the follow-up evidence unless the user explicitly asks for a separate record.

## Vision, OCR, And Model Adapter

Life Vault core does not choose a vision model, hold API keys, call model APIs, render PDFs, run OCR, write token ledgers, or define provider-specific prompts. Model support is entirely host-owned.

Host model adapters should:

1. use only explicitly authorized routes; never infer permission from provider order or available credentials
2. enforce evidence size, page, tile, and model-call budgets
3. handle auth, retries, rate limits, and provider errors
4. write any required usage ledger or billing attribution
5. normalize output into extracted text, extracted facts, confidence, and provenance
6. call `life_vault.py enrich` to persist the result

This lets a deployment use a cloud vision model, local OCR, native PDF text extraction, a custom parser, or no model at all without changing the Life Vault core.

## Extraction Payload

Adapters should normalize extractor output into:

```json
{
  "extractedText": "readable text",
  "extractedFacts": {
    "key": "value"
  },
  "confidence": "medium",
  "extractor": "host-vision-adapter",
  "modelInvocationId": "optional-host-call-id",
  "usage": {
    "inputTokens": 10,
    "outputTokens": 5,
    "totalTokens": 15
  },
  "provider": {
    "name": "host-adapter"
  }
}
```

Then call:

```bash
python3 skills/life-vault/scripts/life_vault.py enrich \
  --record-id "$RECORD_ID" \
  --evidence-path "$EVIDENCE_PATH" \
  --extractor "host-vision-adapter" \
  --confidence medium \
  --text "$EXTRACTED_TEXT" \
  --facts-json "$EXTRACTED_FACTS_JSON"
```

## Skipped Extraction

Adapters may skip enrichment when evidence is unsupported or over budget. A skipped extraction should be reported to the host and leave the original evidence available for later manual processing. Do not write an active enrichment with empty facts just to mark the work as done.

## Local Rules

Local rule learning, parser candidates, shadow comparisons, and active promotion are host governance layers. They may contribute classification signals after policy gates, but candidate and shadow outputs should not become durable user facts by themselves.

Keep user-specific or host-specific fingerprints outside the public skill core unless the pattern has proved broadly portable.

## Provider Parsers

Provider-specific parsers are also host or deployment layers by default. Publish a parser in this reusable package only when it has synthetic fixtures, no private source artifacts, a clear portability story, and regression tests that do not depend on one user's vault.

Until then, provider parsers should output normalized extracted facts through `life_vault.py enrich`, and the public core should remain responsible for durable storage, provenance, indexing, search, and generic document envelope compatibility.
