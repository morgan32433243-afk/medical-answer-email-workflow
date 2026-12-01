from __future__ import annotations

import re


def _replace_tables(markdown: str) -> str:
    lines, result, i = markdown.splitlines(keepends=True), [], 0
    while i < len(lines):
        if i + 1 < len(lines) and "|" in lines[i] and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            result.append("[表格已保留在 HTML 報告附件。]\n")
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip(): i += 1
        else: result.append(lines[i]); i += 1
    return "".join(result)


def plan_messages(markdown: str, limit: int = 1900) -> list[str]:
    if limit < 32: raise ValueError("limit must be at least 32")
    text = _replace_tables(markdown).strip()
    units, current, fenced = [], "", False
    for part in re.split(r"(\n\n+)", text):
        if not part: continue
        if "```" in part: fenced = sum(line.count("```") for line in part.splitlines()) % 2 == 1 if not fenced else False
        if fenced and current: current += part; continue
        if len(current) + len(part) <= limit: current += part; continue
        if current: units.append(current.strip()); current = ""
        if len(part) <= limit: current = part; continue
        # A single long non-code paragraph: split on whitespace, then hard split if needed.
        words = re.split(r"(\s+)", part)
        for word in words:
            if len(current) + len(word) > limit and current: units.append(current.strip()); current = ""
            while len(word) > limit:
                units.append(word[:limit]); word = word[limit:]
            current += word
    if current.strip(): units.append(current.strip())
    if any(len(x) > limit for x in units): raise AssertionError("message limit violated")
    if any(x.count("```") % 2 for x in units):
        # A fenced block is deliberately kept intact; caller must choose a larger limit.
        raise ValueError("a fenced code block exceeds message limit; cannot split safely")
    return units
