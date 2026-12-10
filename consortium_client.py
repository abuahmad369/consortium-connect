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


if __name__ == "__main__":
    client = ConsortiumClient("https://<your-node-domain>", "cak_…")
    result = client.submit(extraction, transaction_id="erp-batch-7-line-42")
    print(result["transaction"]["status"])   # e.g. SUBMITTED_TO_CONSORTIUM
