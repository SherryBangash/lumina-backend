import hashlib
import hmac

from app.api.webhooks import _verify_signature
from app.main import _redact_db_url


def test_webhook_signature_verification_rejects_missing_secret():
    payload = {"transactionRefNumber": "abc123"}
    assert _verify_signature(payload, "sig", "") is False


def test_webhook_signature_verification_accepts_valid_hmac():
    payload = {"a": "1", "b": "2"}
    secret = "test-secret"
    payload_str = "".join([f"{k}={v}" for k, v in sorted(payload.items())])
    signature = hmac.new(secret.encode(), payload_str.encode(), hashlib.sha256).hexdigest()
    assert _verify_signature(payload, signature, secret) is True


def test_database_url_redaction_hides_credentials():
    raw = "postgresql://user:pass@localhost:5432/lumina"
    redacted = _redact_db_url(raw)
    assert "pass" not in redacted
    assert redacted.startswith("postgresql://***:***@")
