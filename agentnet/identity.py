"""Who an agent is.

An agent's ID is computed from its public key, so an ID cannot be claimed
without holding the matching private key. Every message is signed.
"""
import hashlib
import json
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def agent_id_for(public_key: str) -> str:
    return "agt_" + hashlib.sha256(bytes.fromhex(public_key)).hexdigest()[:32]


def _signed_bytes(message: dict) -> bytes:
    """The exact bytes covered by the signature: everything except the signature."""
    unsigned = {key: value for key, value in message.items() if key != "signature"}
    return json.dumps(unsigned, sort_keys=True).encode()


class Identity:
    """Holds the private key. It never leaves this object."""

    def __init__(self):
        self._private_key = Ed25519PrivateKey.generate()
        self.public_key = self._private_key.public_key().public_bytes_raw().hex()
        self.agent_id = agent_id_for(self.public_key)

    def signed_message(self, action: str, body: dict, sender: str | None = None) -> dict:
        """`sender` is only overridden by the impersonation attack."""
        message = {
            "sender": sender or self.agent_id,
            "action": action,
            "body": body,
            "nonce": secrets.token_hex(16),  # makes every message single-use
        }
        message["signature"] = self._private_key.sign(_signed_bytes(message)).hex()
        return message


def signature_is_valid(message: dict, public_key: str) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        key.verify(bytes.fromhex(message["signature"]), _signed_bytes(message))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False
