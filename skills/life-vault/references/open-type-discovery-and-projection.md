# Open Type Discovery And Projection

Life Vault separates three decisions:

1. **Discovery** - what type might this evidence be?
2. **Handling** - how should this sample be stored and normalized now?
3. **Projection** - which optional typed structures may be materialized?

A blocked projection must not erase discovery evidence.

## Optional adapter design (not bundled with the portable helper)

```text
raw evidence
  -> generic extraction
  -> candidate kind/mode/confidence/signals
  -> deterministic effective mode
  -> facts/text/tags
  -> independent candidate ledger
  -> optional typed projection
  -> candidate/shadow/active promotion
```

## Boundary example

A product instruction sheet may be a confident new kind with candidate `formal_document`, effective `fact_spec`, facts/text-only projection, and a retained promotion candidate. `document` describes an artifact; `formal_document` is an operational mode for credential, transaction, event, or obligation semantics.

## Candidate policy

Retain novel candidates when kind, confidence, document-derived signals, and source identity pass policy. Eligibility is mode-neutral. Record candidate and effective modes separately so disagreement can block projection without destroying discovery.

## Promotion policy

Aggregate independent evidence and decide canonical mode, fields, quality gates, answer surfaces, and typed projections. Missing or conflicting mode remains blocked. A promoted fact/spec family has no implicit `documentEnvelope` target.

## Projection policy

`documentEnvelope` requires a registered formal family, strong deterministic formal structure, or mature parser output passing family gates. Model mode alone is insufficient. Fact/spec and unknown records remain useful through facts, text, tags, summaries, and candidate evidence.
