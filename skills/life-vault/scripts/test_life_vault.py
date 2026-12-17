#!/usr/bin/env python3
"""Synthetic smoke tests for the public Life Vault helper."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


SCRIPT = Path(__file__).with_name("life_vault.py")


def run_json(vault: Path, *args: str):
    cmd = [sys.executable, str(SCRIPT), "--vault-dir", str(vault), "--json", *args]
    completed = subprocess.run(cmd, text=True, capture_output=True, check=True)
    return json.loads(completed.stdout)


def main() -> int:
    from check_install import check
    check()
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "vault"

        init = run_json(vault, "init")
        assert init["status"] == "ok"

        alias = run_json(vault, "alias-add", "--text", "remember", "--locale", "en")
        assert alias["text"] == "remember"

        alias_test = run_json(vault, "alias-test", "--text", "remember: Kitchen bulb socket E27")
        assert alias_test["body"] == "Kitchen bulb socket E27"

        evidence = Path(tmp) / "receipt.txt"
        evidence.write_text("Example Store receipt sample", encoding="utf-8")

        record = run_json(
            vault,
            "capture",
            "--text",
            "remember Kitchen bulb socket E27 warm white 2700K",
            "--evidence",
            str(evidence),
        )
        assert record["facts"]["socket"] == "E27"
        assert record["facts"]["color"] == "warm white"
        assert record["evidence"][0]["sha256"]

        results = run_json(vault, "search", "--query", "kitchen bulb E27")
        assert results and results[0]["id"] == record["id"]

        updated = run_json(
            vault,
            "update",
            "--query",
            "kitchen bulb",
            "--title",
            "Kitchen bulb spec",
            "--fact",
            "socket=GU10",
        )
        assert updated["title"] == "Kitchen bulb spec"
        assert updated["facts"]["socket"] == "GU10"
        assert any(change["field"] == "title" for change in updated["history"][0]["changes"])
        assert any(change["field"] == "facts.socket" and change["old"] == "E27" for change in updated["history"][0]["changes"])

        post = run_json(vault, "search", "--query", "GU10")
        assert post and post[0]["id"] == record["id"]

        prompt_record = run_json(vault, "capture", "--text", "remember Follow-up ticket")
        follow_up_evidence = Path(tmp) / "follow-up-ticket.pdf"
        follow_up_evidence.write_text("Example follow-up ticket evidence", encoding="utf-8")
        attached = run_json(
            vault,
            "attach-evidence",
            "--record-id",
            prompt_record["id"],
            "--evidence",
            str(follow_up_evidence),
        )
        assert attached["id"] == prompt_record["id"]
        assert len(attached["evidence"]) == 1
        assert attached["evidence"][0]["sha256"]
        assert attached["history"][-1]["changes"][0]["field"] == "evidence"

        attached_again = run_json(
            vault,
            "attach-evidence",
            "--record-id",
            prompt_record["id"],
            "--evidence",
            str(follow_up_evidence),
        )
        assert len(attached_again["evidence"]) == 1

        enriched = run_json(
            vault,
            "enrich",
            "--record-id",
            record["id"],
            "--evidence-path",
            record["evidence"][0]["path"],
            "--extractor",
            "test-vision-adapter",
            "--confidence",
            "medium",
            "--text",
            "Example Store tax invoice total 123.45 USD",
            "--fact",
            "merchant=Example Store",
            "--fact",
            "total=123.45 USD",
            "--model-invocation-id",
            "test-call-001",
            "--usage-json",
            '{"inputTokens":10,"outputTokens":5,"totalTokens":15}',
            "--provider-json",
            '{"name":"test"}',
            "--summary",
            "Example Store tax invoice total 123.45 USD.",
            "--summary-source",
            "model",
            "--document-kind-suggestion",
            "tax_invoice",
        )
        active = enriched["enrichments"][0]
        assert active["extractedFacts"]["merchant"] == "Example Store"
        assert active["sourceEvidence"]["sha256"] == record["evidence"][0]["sha256"]
        assert active["modelInvocationId"] == "test-call-001"
        assert active["summary"] == "Example Store tax invoice total 123.45 USD."
        assert active["displaySummary"] == "Example Store tax invoice total 123.45 USD."
        assert active["summarySource"] == "model"
        assert active["documentKindSuggestion"] == "tax_invoice"

        summary_updated = run_json(
            vault,
            "enrichment-summary-set",
            "--record-id",
            record["id"],
            "--summary",
            "Example Store receipt summary updated.",
        )
        assert summary_updated["enrichments"][0]["summary"] == "Example Store receipt summary updated."

        enriched_results = run_json(vault, "search", "--query", "123.45")
        assert enriched_results and enriched_results[0]["id"] == record["id"]
        assert enriched_results[0]["enrichments"][0]["extractedFacts"]["total"] == "123.45 USD"

        receipt = run_json(
            vault,
            "enrich",
            "--record-id",
            record["id"],
            "--evidence-path",
            record["evidence"][0]["path"],
            "--extractor",
            "test-receipt-v1-adapter",
            "--confidence",
            "medium",
            "--text",
            "Example Store item 185.00 paid by card TOKENOLD999",
            "--facts-json",
            json.dumps(
                {
                    "schemaVersion": "receipt-v1",
                    "legacyMarker": "TOKENOLD999",
                    "document": {"kind": "tax_invoice", "issueDate": "2026-06-06"},
                    "payments": [{"method": "card", "amount": "185.00"}],
                    "retailReceipt": {
                        "lineItems": [
                            {"name": "Example item", "barcode": "000111222333", "amount": "185.00"}
                        ]
                    },
                }
            ),
        )
        receipt_facts = receipt["enrichments"][-1]["extractedFacts"]
        assert receipt_facts["schemaVersion"] == "receipt-v1"
        assert receipt_facts["documentEnvelope"]["document"]["kind"] == "tax_invoice"
        assert receipt_facts["documentEnvelope"]["items"][0]["barcode"] == "000111222333"

        replaced = run_json(
            vault,
            "enrich",
            "--record-id",
            record["id"],
            "--evidence-path",
            record["evidence"][0]["path"],
            "--extractor",
            "test-receipt-v1-adapter",
            "--confidence",
            "high",
            "--replace-existing",
            "--text",
            "Example Store corrected TOKENNEW999",
            "--facts-json",
            json.dumps(
                {
                    "schemaVersion": "receipt-v1",
                    "legacyMarker": "TOKENNEW999",
                    "document": {"kind": "tax_invoice", "issueDate": "2026-06-07"},
                    "payments": [{"method": "card", "amount": "186.00"}],
                    "retailReceipt": {
                        "lineItems": [
                            {"name": "Example item corrected", "barcode": "000111222333", "amount": "186.00"}
                        ]
                    },
                }
            ),
        )
        assert replaced["enrichments"][0]["status"] == "superseded"
        assert replaced["enrichments"][-1]["status"] == "active"
        assert replaced["enrichments"][0]["id"] in replaced["enrichments"][-1]["replaces"]

        old_results = run_json(vault, "search", "--query", "TOKENOLD999")
        assert not any(item["id"] == record["id"] for item in old_results)

        new_results = run_json(vault, "search", "--query", "TOKENNEW999")
        assert new_results and new_results[0]["id"] == record["id"]
        assert all(item.get("status", "active") == "active" for item in new_results[0]["activeEnrichments"])

        itinerary = run_json(
            vault,
            "enrich",
            "--record-id",
            record["id"],
            "--extractor",
            "test-document-v1-adapter",
            "--confidence",
            "medium",
            "--text",
            "Example Rail itinerary booking ABC123 Origin to Destination",
            "--facts-json",
            json.dumps(
                {
                    "schemaVersion": "document-v1",
                    "document": {"kind": "travel_itinerary", "title": "Example Rail itinerary"},
                    "identifiers": [{"type": "booking_reference", "value": "ABC123"}],
                    "events": [
                        {
                            "type": "rail_segment",
                            "from": "Origin Station",
                            "to": "Destination Station",
                            "startsAt": "2026-08-01T09:30",
                        }
                    ],
                    "observations": [{"key": "seat", "value": "12A"}],
                    "typed": {
                        "travelItineraryDraft": {
                            "provider": "Example Rail",
                            "bookingReference": "ABC123",
                        }
                    },
                }
            ),
        )
        itinerary_facts = itinerary["enrichments"][-1]["extractedFacts"]
        assert itinerary_facts["documentEnvelope"]["document"]["kind"] == "travel_itinerary"
        assert itinerary_facts["documentEnvelope"]["typed"]["travelItineraryDraft"]["provider"] == "Example Rail"

        date_results = run_json(vault, "search", "--query", "2026.8.1 itinerary ABC123")
        assert date_results and date_results[0]["id"] == record["id"]

        itinerary_replaced = run_json(
            vault,
            "enrich",
            "--record-id",
            record["id"],
            "--extractor",
            "test-document-v1-adapter",
            "--confidence",
            "high",
            "--replace-existing",
            "--text",
            "Example Rail itinerary booking ABC123 corrected",
            "--facts-json",
            json.dumps(
                {
                    "schemaVersion": "document-v1",
                    "document": {"kind": "travel_itinerary", "title": "Example Rail itinerary"},
                    "identifiers": [{"type": "booking_reference", "value": "ABC123"}],
                    "typed": {"travelItineraryDraft": {"provider": "Example Rail"}},
                }
            ),
        )
        active_after_doc_replace = [
            item for item in itinerary_replaced["enrichments"] if item.get("status", "active") == "active"
        ]
        assert len(active_after_doc_replace) == 1
        assert active_after_doc_replace[0]["extractedFacts"]["schemaVersion"] == "document-v1"

    print("life-vault public synthetic tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
