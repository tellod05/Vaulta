from __future__ import annotations

from email.utils import getaddresses

from email_validator import EmailNotValidError, validate_email

# Abuse guard: RFC 5322 allows long lines; keep a practical cap for stored payloads.
_MAX_TO_HEADER_CHARS = 8000


def normalize_recipient_to_header(raw: str) -> str:
    """
    Parse a To field (one address or comma/semicolon-separated list, optional display names)
    into a single RFC-style header value with normalized addresses.

    Recipients are not registered in Google Cloud; any valid address can appear here.
    """
    s = (raw or "").strip().replace(";", ",")
    if not s:
        raise ValueError("Recipient field is empty")

    pairs = getaddresses([s])
    out: list[str] = []
    seen: set[str] = set()
    for _, addr in pairs:
        a = addr.strip()
        if not a:
            continue
        try:
            norm = validate_email(a, check_deliverability=False).ascii_email
        except EmailNotValidError as e:
            raise ValueError(f"Invalid recipient address {a!r}: {e}") from e
        key = norm.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(norm)

    if not out:
        raise ValueError("No valid recipient addresses")

    header = ", ".join(out)
    if len(header) > _MAX_TO_HEADER_CHARS:
        raise ValueError(f"Recipient list is too long (max {_MAX_TO_HEADER_CHARS} characters)")
    return header
