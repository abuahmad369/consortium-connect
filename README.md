# consortium-connect
<div align="center">

# Consortium AI — Integration Connector

**Pipe transactions from your core-banking system into a Consortium AI node,
machine-to-machine.** Submit LLM-extracted invoice data, receive the gate
decision in the same response, and let the node handle anonymization,
consortium delivery, and the audit trail.

`REST` · `Bearer API keys` · `Python 3.10+` · `zero required dependencies beyond requests`

</div>

> This connector talks to the **public integration API** of a Consortium AI
> node. The node itself is proprietary software — this repository documents
> and wraps its stable, versioned API surface so your integration never needs
> to know what's inside.

---

## How it works

```
Your core-banking system ──► POST /api/transactions (Bearer cak_…)
                                   │
                     confidence gate (the node's, not yours)
                          │                     │
                  AUTO_APPROVED         PENDING_MANUAL_REVIEW
                          │                     │
              anonymize (SHA-256) ◄── human reviewer approves
                          │
              consortium delivery + immutable audit
```

You send structured invoice data; the node decides. **Your integration never
implements compliance logic** — the gate, thresholds, and anonymization all
live server-side where the bank's compliance team governs them.

## 5-Minute Quickstart

### 1 · Get an API key

In the Consortium AI app: **Settings → API keys → Create key**. Copy the
`cak_…` secret immediately — it is shown once and stored only as a SHA-256
hash. Treat it like a password. (The in-app **API playground** lets you fire
a test request and copy a working cURL command before writing any code.)

### 2 · Submit your first transaction

```bash
curl -X POST 'https://<your-node-domain>/api/transactions' \
  -H 'Authorization: Bearer cak_YOUR_KEY_HERE' \
  -H 'Content-Type: application/json' \
  -d '{
    "transaction_id": "your-idempotency-key-001",
    "extraction": {
      "schema_version": "1.0",
      "invoice_number": "INV-2026-0042",
      "invoice_number_confidence": 0.97,
      "issue_date": "2026-06-30",
      "total_amount": 500000,
      "total_amount_confidence": 0.96,
      "currency": "USD",
      "supplier_identity": "SUP-ACME-INTL-01",
      "buyer_identity": "BUY-GLOBEX-EU-02",
      "items_summary": "Industrial centrifugal pumps, 40 units"
    }
  }'
```

### 3 · Read the decision

```json
{
  "transaction": {
    "id": "your-idempotency-key-001",
    "status": "SUBMITTED_TO_CONSORTIUM",
    "gating": {
      "status": "AUTO_APPROVED",
      "threshold_applied": 0.95,
      "field_scores": { "invoice_number": 0.97, "total_amount": 0.96 },
      "failing_fields": [],
      "reason": "All 2 critical field(s) met or exceeded confidence threshold…"
    },
    "anonymized": {
      "invoice_number_hash": "a4254b63…",
      "supplier_identity_hash": "d619338c…",
      "total_amount": 500000, "currency": "USD"
    }
  }
}
```

The gate decision, the anonymized payload that left the node, and the
consortium delivery result — one call, fully audited under your key's
identity (`by api-key:cak_…` in the node's audit trail).

## Python Client

```python
import requests

class ConsortiumClient:
    """Minimal client for a Consortium AI node's integration API."""

    def __init__(self, base_url: str, api_key: str, timeout: int = 60):
        if not api_key.startswith("cak_"):
            raise ValueError("api_key must be a cak_ secret from Settings → API keys")
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        })
        self.timeout = timeout

    def submit(self, extraction: dict, transaction_id: str | None = None) -> dict:
        """Gate one extraction. Raises ConsortiumError on any non-2xx."""
        body = {"extraction": extraction}
        if transaction_id:
            body["transaction_id"] = transaction_id  # idempotency: reuse = 409
        r = self.session.post(f"{self.base_url}/api/transactions",
                              json=body, timeout=self.timeout)
        return self._handle(r)

    def list_transactions(self, status: str | None = None) -> list[dict]:
        params = {"status": status} if status else {}
        r = self.session.get(f"{self.base_url}/api/transactions",
                             params=params, timeout=self.timeout)
        return self._handle(r)["transactions"]

    def retry(self, transaction_id: str) -> dict:
        """Re-attempt consortium delivery for a SUBMISSION_FAILED transaction."""
        r = self.session.post(
            f"{self.base_url}/api/transactions/{transaction_id}/retry",
            json={}, timeout=self.timeout)
        return self._handle(r)

    @staticmethod
    def _handle(r: requests.Response) -> dict:
        data = r.json()
        if not r.ok:
            raise ConsortiumError(data.get("error", "unknown"),
                                  data.get("message", r.reason), r.status_code)
        return data

class ConsortiumError(Exception):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(f"[{status}] {code}: {message}")
        self.code, self.status = code, status
```

```python
client = ConsortiumClient("https://<your-node-domain>", "cak_…")
result = client.submit(extraction, transaction_id="erp-batch-7-line-42")
print(result["transaction"]["status"])   # e.g. SUBMITTED_TO_CONSORTIUM
```

## API Reference

### Authentication
`Authorization: Bearer cak_…` on every request. Keys are **workspace-bound**:
a key acts only on its own workspace and cannot delegate. Invalid or revoked
keys receive `401` — never a silent downgrade.

### Endpoints

| Method & path | Purpose |
|---|---|
| `POST /api/transactions` | Gate + route one extraction (idempotent via `transaction_id`) |
| `GET  /api/transactions?status=` | List the workspace's transactions |
| `POST /api/transactions/{id}/retry` | Re-attempt a `SUBMISSION_FAILED` delivery |

### Extraction schema

Confidence fields are **per-field, 0..1, and load-bearing**: a missing
confidence is treated as `0.0` and fails the gate (never passes silently).
Send what your extractor actually knows — the gate rewards honesty.

| Field | Type | Notes |
|---|---|---|
| `invoice_number` / `_confidence` | string / number | critical field |
| `total_amount` / `_confidence` | number / number | critical field |
| `supplier_identity`, `buyer_identity` | string | hashed before leaving the node |
| `issue_date` | `YYYY-MM-DD` | clear (risk scoring) |
| `currency` | ISO-4217 | clear (risk scoring) |
| `items_summary` | string ≤2000 | leaves only as an embedding |

### Transaction statuses

`AUTO_APPROVED → SUBMITTED_TO_CONSORTIUM` · `PENDING_MANUAL_REVIEW` (a human
decides in-app) · `SUBMISSION_FAILED` (delivery failed; persisted, audited,
retriable) · `REVIEW_REJECTED`.

### Error taxonomy

Every error is `{ "error": "<stable_code>", "message": "<human sentence>" }`.

| Status | Code | Meaning |
|---|---|---|
| 400 | `invalid_input` | Malformed body/fields |
| 401 | `unauthorized` | Missing/invalid/revoked key |
| 403 | `forbidden` | Key used outside its workspace |
| 409 | `duplicate` | `transaction_id` already processed (idempotency working) |
| 422 | `unusable_input` | Valid JSON, unusable extraction |
| 429 | `rate_limited` | Daily limit reached (scales with the workspace tier) |
| 502 | `consortium_unavailable` | Delivery failed — transaction saved, retriable |

**Retry guidance:** treat `429` and `502` as retriable (the node has already
persisted your transaction on `502` — call `retry`, don't resubmit). Treat
`4xx` as bugs in your integration. `409` on a reused `transaction_id` means
idempotency did its job.

## Node-to-Node (bank ↔ bank)

Connecting two institutions is configuration, not code: each node exposes a
bearer-keyed signal inbox that **rejects raw identity fields at the API**
(`400 raw_identity_rejected`) — only SHA-256 hashes cross the wire. Exchange
inbox credentials out of band and set two environment variables per side.
Full runbook lives in the node's **Partners** page.

## Security Notes for Integrators

- Store the `cak_` secret in your secret manager — it cannot be re-displayed
  (the node keeps only its hash). Rotation = revoke + create, both audited.
- Every request your key makes is attributed in the bank's immutable audit
  trail. That's a feature: your integration is examiner-visible by design.
- Never send raw customer documents through this API — send the extraction.
  Document upload/extraction happens in-app under the bank's own AI provider.

---

<div align="center">
<sub>The connector examples in this repository are provided for integration
purposes. The Consortium AI node software is proprietary — Copyright © 2026
Consortium AI, All Rights Reserved. Licensing: abuahmad105116@gmail.com</sub>
</div>
