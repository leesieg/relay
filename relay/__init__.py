"""Relay, a local-first personal agent."""
import hmac


def workspace_proof(token, session):
    """Bind a specific desktop session to the local workspace without disclosing its token."""
    return hmac.digest(token.encode(), session.encode(), "sha256").hex()
