"""Compact, broker-safe identity comments for MT5 orders."""

from __future__ import annotations

import string


ORDER_COMMENT_PREFIX = "TSP2|"
ORDER_COMMENT_TOKEN_LENGTH = 16
MAX_ORDER_COMMENT_LENGTH = 31
_HEX_DIGITS = frozenset(string.hexdigits)


def encode_order_comment(submission_uuid: str) -> str:
    """Encode a submission identity within MT5's 31-character comment limit."""
    normalized = _normalize_submission_uuid(submission_uuid)
    comment = f"{ORDER_COMMENT_PREFIX}{normalized[:ORDER_COMMENT_TOKEN_LENGTH]}"
    if len(comment) > MAX_ORDER_COMMENT_LENGTH or not comment.isascii():
        raise ValueError("Encoded order comment is not MT5-safe")
    return comment


def decode_order_comment(comment: object) -> str | None:
    """Return a valid compact token from an MT5 comment, otherwise ``None``."""
    if not isinstance(comment, str) or not comment.startswith(ORDER_COMMENT_PREFIX):
        return None
    token = comment[len(ORDER_COMMENT_PREFIX) :]
    if len(token) != ORDER_COMMENT_TOKEN_LENGTH or not token.isascii():
        return None
    if any(character not in _HEX_DIGITS for character in token):
        return None
    return token.lower()


def token_matches(token: str | None, submission_uuid: str) -> bool:
    """Match an observed compact token against the full local submission UUID."""
    if token is None:
        return False
    try:
        normalized = _normalize_submission_uuid(submission_uuid)
    except ValueError:
        return False
    return normalized.startswith(token.lower())


def _normalize_submission_uuid(submission_uuid: str) -> str:
    if not isinstance(submission_uuid, str):
        raise ValueError("submission_uuid must be a string")
    normalized = submission_uuid.replace("-", "").lower()
    if len(normalized) < ORDER_COMMENT_TOKEN_LENGTH or any(character not in _HEX_DIGITS for character in normalized):
        raise ValueError("submission_uuid must contain at least 16 hexadecimal characters")
    return normalized
