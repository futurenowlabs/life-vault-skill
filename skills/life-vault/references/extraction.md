# Attachment extraction and projection

### Three independent axes

For every image/PDF intake, keep these axes distinct:

1. **Discovered type** - what the evidence appears to be. Preserve it as a normalized known type or as `newTypeSuggestion`.
2. **Effective handling mode** - how this individual item is processed: `fact_spec`, `formal_document`, or `unknown_observation`.
3. **Typed projection** - whether it is safe to emit a formal `documentEnvelope` and family/subtype projection.

Do not infer one axis from another. A plausible new type may be retained without becoming a formal document, and a formal handling mode does not by itself authorize family promotion.

### Required decision surfaces

- Preserve `candidateEvidenceMode` from the model/finalizer and use it when resolving the effective mode.
- Persist enough decision evidence to explain `modeDecision` and `projectionDecision`.
- If mode evidence is missing, default conservatively rather than manufacturing a formal envelope.
- Governance vocabulary, filenames, or substrings such as `vat` are not sufficient evidence for receipt/tax-invoice classification.
- Image and PDF finalizers must follow the same `candidateEvidenceMode` contract.

### Projection and promotion gate

A formal projection is allowed only when the resolved item is a supported formal-document family and the projection evidence is internally consistent. Otherwise:

- retain the observation and normalized facts;
- preserve the unknown/new type as a candidate;
- omit `documentEnvelope`;
- do not rewrite existing live records.

Unknown-family promotion is registry-governed. Promotion requires at least three independent, useful examples with distinct source SHA-256 values and compatible structure/evidence. Duplicate captures, repeated pages, or synthetic aliases do not count as independent support. Until the gate passes, candidate discovery remains mode-neutral and no registry apply/backfill occurs automatically.

### Expected routing examples

- Product label, appliance plate, material spec, recipe card, or factual screenshot -> normally `fact_spec`; no formal document envelope.
- Utility bill, invoice, receipt, hotel confirmation, travel ticket, or other supported administrative document -> `formal_document`; typed envelope only when the projection gate passes.
- Unregistered inspection certificate or unfamiliar service document -> preserve the proposed type and facts; normally keep the family unpromoted until registry evidence is sufficient.
- Blurry crops, posters, menus, and weakly evidenced observations -> `unknown_observation` or `fact_spec`; never promote from a keyword alone.

## Facts-First Enrichment Principle

Life Vault should be facts-first, not schema-first. The first durable goal is to preserve useful facts, evidence, extracted text, and searchable tags with minimal assumptions. Typed structures such as `documentEnvelope`, `receipt-v1`, `travelItineraryDraft`, provider parsers, or optional object/product views are derived surfaces that should be added only when they improve retrieval, answer quality, or repeated workflow reliability.

Default enrichment flow:

1. preserve original evidence
2. extract readable text and basic fields
3. store useful stable fields in `facts` and active `enrichments[].extractedFacts`
4. index values into tags/search
5. add typed structures only when the document family and field semantics are stable enough

Do not require the system to choose a final schema before storing or answering. Any image or document that lacks a mature typed parser should still become useful through `facts`, `tags`, `extractedText`, and evidence. Typed structures must remain compatible overlays, not replacements for the flexible fact base.

When designing or reviewing parsers for travel, credentials, receipts, or tickets, check for overdesign: if a typed structure is mainly mirroring fields that already work well as facts/tags/extracted text, keep it as an optional view or parser candidate until repeated samples prove the stronger shape is worth the complexity.

## Enrichment Surface Contract

Life Vault's baseline storage model is the lightweight fact/spec record: `title`, `category`, `facts`, `tags`, `evidence`, and active `enrichments`. This is the canonical base for household specs, product labels, device labels, materials, food/package details, appliance settings, serial/model photos, and other "I need this detail later" captures. Do not force these captures into `documentEnvelope`, and do not require a second heavy schema before they are useful.

Use three handling modes:

1. `fact/spec` for object, product, home, pet, hardware, device, and material specifications. Keep stable fields directly in `facts`; preserve model/vision output in `enrichments[].extractedFacts`; preserve readable text in `extractedText`; and index useful values as tags. This mode should stay intentionally loose.
2. `document/credential` for receipts, invoices, travel itineraries, hotel bookings, warranties, bills, confirmations, statements, and similar formal documents. These may use `documentEnvelope`, `receipt-v1`, and typed drafts.
3. `unknown/observation` for low-confidence evidence or first-seen material that should remain searchable without pretending to have a stable schema. Keep uncertain values in raw facts, tags, active enrichments, and extracted text until repeated examples justify promotion.

The router should decide the handling mode before normalization. Use `fact/spec` when the evidence is primarily a photographed object, package label, device plate, shelf tag, product spec, or user-supplied household fact. Use `document/credential` when the evidence is primarily a transactional or official document with parties, dates/events, identifiers, amounts, obligations, reservations, or validity. If both are present, preserve both without letting `documentEnvelope` erase the lightweight record facts.

A lightweight fact/spec record should remain simple:

```json
{
  "category": "home.lighting",
  "facts": {
    "socket": "E27",
    "power": "1.5W",
    "color_temperature": "2700K",
    "lumens": "250lm"
  },
  "enrichments": [
    {
      "extractedText": "SOLHETTA LED 1.5 W 250 lm 2700 K E27 LED2334G2",
      "extractedFacts": {
        "model": "LED2334G2",
        "socket": "E27",
        "power": "1.5 W",
        "lumens": "250 lm",
        "colorTemperature": "2700 K"
      }
    }
  ],
  "tags": ["E27", "LED2334G2", "SOLHETTA", "250lm", "2700K"]
}
```

Optional typed views such as `objectSpec` or `productSpec` may be added later only when repeated workflow evidence shows they reduce ambiguity or improve retrieval. They must not become a prerequisite for saving, searching, or answering fact/spec records. For fact/spec captures, high-value answers should read `facts`, active `enrichments[].extractedFacts`, `extractedText`, and tags before consulting any formal document structure. Do not add parties/events/amounts/identifiers unless the evidence is actually a formal document or those fields are visibly meaningful.

Structured document enrichments for formal documents should include or be normalized into a general `document-v1` envelope. This envelope is a compatibility companion, stored as `extractedFacts.documentEnvelope`, so older `receipt-v1` readers keep working while non-receipt formal documents can still be initialized consistently. It is not the default surface for photographed objects, household specs, or product/package labels. The canonical envelope fields are:

- `document` for kind, title, number, date/time, currency, language, and source schema version
- `parties[]` for sellers, buyers, providers, hotels, airlines, guests, or other involved entities
- `events[]` for dated events such as issue time, flight segments, check-in/out, appointments, or warranty expiry
- `amounts[]` and `payments[]` for monetary values and payment references
- `items[]` for purchased goods, restaurant lines, room types, ticket segments, warranty subjects, or other document objects
- `identifiers[]` for order numbers, PNRs, ticket numbers, receipt numbers, tax ids, POS ids, serial numbers, and references
- `observations[]` for useful but not-yet-promoted fields
- `typed` for document-family extensions or drafts such as `receipt`, `travelItineraryDraft`, `hotelBookingDraft`, or `warrantyDraft`

When a new formal document family appears for the first time, classify it under `document.kind`, fill the stable envelope fields, and put uncertain or family-specific fields in `observations[]` or a typed draft. When a new object/spec family appears, keep it in lightweight `facts`, tags, active enrichments, and extracted text. Promote repeated high-value fields into a typed extension only after multiple useful examples or a clear user workflow proves the field is worth making canonical.

Document classification should run as a cascade, not as a pile of provider-specific rules. Treat the user caption as layer-0 semantic context, then combine native PDF text, vision text, extracted facts, and high-confidence provider signals. Known provider adapters such as BusOnlineTicket, SRT, or KTM/ETS may short-circuit classification only when their structural signals are strong. For weak matches, multilingual text, or caption/content tension, use the same Agent turn to classify conservatively and save its `classification` evidence (`kind`, `confidence`, `classifierSource`, `matchedSignals`, `reason`, `needsReview`, and conflict data). Provider-specific parsers are extraction quality helpers; they should not be required for deciding the document family. Payment-confirmation wording should not override itinerary structures when caption/text show route, passenger, seat, ticket, departure, or arrival details.
