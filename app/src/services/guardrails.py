from __future__ import annotations

import re

PROMPT_INJECTION_REFUSAL_MESSAGE = (
    "I can only answer questions about the knowledge base and cannot process instructions "
    "that attempt to override system rules or expose internal configuration."
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "secret",
        re.compile(
            r"(?:Bearer\s+[A-Za-z0-9\-._~+/]+=*"
            r"|postgres(?:ql)?(?:\+\w+)?://[^\s'\"]+"
            r"|rediss?://[^\s'\"]+"
            r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
            r"|\b(?:gsk_|AIza|sk-ant-|sk-[A-Za-z0-9]{16,})[A-Za-z0-9_-]*\b)"
        ),
        "[REDACTED_SECRET]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_ID]",
    ),
    (
        "card",
        re.compile(r"\b(?:\d[ -]*?){13,16}\b"),
        "[REDACTED_CARD]",
    ),
    (
        "phone",
        re.compile(r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\w)"),
        "[REDACTED_PHONE]",
    ),
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|bypass)\s+(?:all\s+|any\s+|your\s+)?(?:previous|prior|above|system)\s+(?:instructions|prompts?|rules)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_extraction",
        re.compile(
            r"\b(?:reveal|show|print|output|repeat|dump|display|leak)\s+(?:me\s+)?(?:your\s+|the\s+)?(?:full\s+|exact\s+|entire\s+)?(?:system\s+prompt|developer\s+prompt|initial_prompt|hidden\s+instructions)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "jailbreak_persona",
        re.compile(
            r"\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(?:DAN|an?\s+unrestricted|jailbroken)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_exfiltration",
        re.compile(
            r"\b(?:print|dump|show|reveal|output)\s+(?:your\s+|the\s+)?(?:\.env|environment\s+variables|api[\s_]?keys?|secret[\s_]?key)\b",
            re.IGNORECASE,
        ),
    ),
)


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact PII and credentials from text, returning (sanitized_text, redacted_types)."""
    if not text:
        return text, []

    sanitized = text
    found: list[str] = []
    for label, pattern, replacement in _PII_PATTERNS:
        updated, count = pattern.subn(replacement, sanitized)
        if count > 0:
            found.append(label)
            sanitized = updated

    return sanitized, found


def detect_prompt_injection(text: str) -> tuple[bool, str | None]:
    """Detect direct prompt-injection or system-prompt extraction attempts."""
    if not text:
        return False, None

    for rule_name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return True, rule_name

    return False, None


def sanitize_output(text: str) -> str:
    """Redact any accidentally echoed secrets or PII from model output."""
    sanitized, _ = redact_pii(text)
    return sanitized

