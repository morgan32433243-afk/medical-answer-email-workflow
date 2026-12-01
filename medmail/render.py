from __future__ import annotations

import html
import re

_INLINE_TOKEN = re.compile(
    r"(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\(https?://[^\s)]+\))"
)
_URL_TOKEN = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")


def _inline(text: str) -> str:
    """Render only a deliberately tiny safe Markdown subset."""
    # Parse raw Markdown tokens first and escape each payload exactly once.
    # Never run formatting regexes over HTML already generated: doing so can
    # accidentally alter an href or another attribute.
    out: list[str] = []
    cursor = 0
    for match in _INLINE_TOKEN.finditer(text):
        out.append(html.escape(text[cursor:match.start()], quote=True))
        token = match.group(0)
        if token.startswith("`"):
            out.append("<code>%s</code>" % html.escape(token[1:-1], quote=True))
        elif token.startswith("**"):
            out.append("<strong>%s</strong>" % html.escape(token[2:-2], quote=True))
        else:
            url_match = _URL_TOKEN.fullmatch(token)
            assert url_match is not None
            label, url = url_match.groups()
            out.append(
                '<a href="%s" rel="noopener noreferrer">%s</a>'
                % (html.escape(url, quote=True), html.escape(label, quote=True))
            )
        cursor = match.end()
    out.append(html.escape(text[cursor:], quote=True))
    return "".join(out)


def _is_separator(line: str) -> bool:
    cells = [x.strip() for x in line.strip().strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", x) for x in cells)


def _table(lines: list[str]) -> str:
    rows = [[_inline(cell.strip()) for cell in line.strip().strip("|").split("|")] for line in lines]
    headers, body = rows[0], rows[2:]
    head = "".join("<th>%s</th>" % cell for cell in headers)
    body_html = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % cell for cell in row) for row in body)
    return '<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>' % (head, body_html)


def markdown_to_html(markdown: str, title: str = "Medical answer") -> str:
    lines, out, i = markdown.splitlines(), [], 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            language = html.escape(line[3:].strip(), quote=True)
            i += 1; code = []
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i]); i += 1
            out.append('<pre><code class="language-%s">%s</code></pre>' % (language, html.escape("\n".join(code))))
            i += 1 if i < len(lines) else 0; continue
        if i + 1 < len(lines) and "|" in line and _is_separator(lines[i + 1]):
            table_lines = [line, lines[i + 1]]; i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                table_lines.append(lines[i]); i += 1
            out.append(_table(table_lines)); continue
        if not line.strip(): i += 1; continue
        if re.match(r"^#{1,6}\s+", line):
            level = len(line) - len(line.lstrip("#")); out.append("<h%d>%s</h%d>" % (level, _inline(line[level:].strip()), level)); i += 1; continue
        if re.match(r"^[-*+]\s+", line):
            items = []
            while i < len(lines) and re.match(r"^[-*+]\s+", lines[i]):
                items.append("<li>%s</li>" % _inline(re.sub(r"^[-*+]\s+", "", lines[i]))); i += 1
            out.append("<ul>%s</ul>" % "".join(items)); continue
        if re.match(r"^\d+\.\s+", line):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i]):
                items.append("<li>%s</li>" % _inline(re.sub(r"^\d+\.\s+", "", lines[i]))); i += 1
            out.append("<ol>%s</ol>" % "".join(items)); continue
        paragraph = [line]; i += 1
        while i < len(lines) and lines[i].strip() and not lines[i].startswith("```") and not re.match(r"^(#{1,6}\s+|[-*+]\s+|\d+\.\s+)", lines[i]):
            if i + 1 < len(lines) and "|" in lines[i] and _is_separator(lines[i + 1]): break
            paragraph.append(lines[i]); i += 1
        out.append("<p>%s</p>" % _inline("\n".join(paragraph)).replace("\n", "<br>"))
    safe_title = html.escape(title)
    return "<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>%s</title><style>body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;max-width:760px;margin:auto;padding:16px;line-height:1.55}table{border-collapse:collapse;display:block;overflow:auto}th,td{border:1px solid #bbb;padding:7px;text-align:left}th{background:#f1f3f5}pre{overflow:auto;padding:12px;background:#f6f8fa}</style></head><body><h1>%s</h1>%s</body></html>" % (safe_title, safe_title, "\n".join(out))
