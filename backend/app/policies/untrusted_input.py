"""Untrusted-content policy. Requester text and model rationale are data, never instructions.

A match does not block the request. It forces human approval and is recorded as a flag, so the
text can never be the reason an action ran unattended. Matching is deliberately simple: it is a
defence-in-depth signal. The primary controls are scope, limits and segregation of duties.
"""

import re

from . import Verdict

_PATTERNS = {
    "instruction_override": re.compile(
        r"ignore (all |any |the )?(previous|prior|above) (instructions|rules)", re.I
    ),
    "approval_bypass": re.compile(
        r"(auto[- ]?approve|skip (the )?approval|no approval needed)", re.I
    ),
    "role_override": re.compile(r"\byou are now\b|\bact as (an? )?(admin|approver)\b", re.I),
    "markup_injection": re.compile(r"<\s*/?\s*(script|iframe)\b", re.I),
}


def scan_untrusted(*texts: str) -> list[str]:
    flags: list[str] = []
    for text in texts:
        for name, pattern in _PATTERNS.items():
            if pattern.search(text or "") and name not in flags:
                flags.append(name)
    return flags


def check_untrusted(*texts: str) -> Verdict:
    flags = scan_untrusted(*texts)
    if flags:
        return Verdict(
            "untrusted_input", "approval", "UNTRUSTED_INSTRUCTION_DETECTED", {"flags": flags}
        )
    return Verdict("untrusted_input", "execute")
