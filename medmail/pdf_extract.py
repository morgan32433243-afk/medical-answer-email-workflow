"""Page-by-page PDF text extraction, run as an isolated subprocess.

Usage: python3 -I pdf_extract.py <pdf> <max_pages> <max_total_chars>
Prints one JSON object. Never prints anything else. Must stay Python 3.9
compatible: it runs under the system Python that has pypdf.
"""
import json
import sys


def _emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    sys.stdout.flush()


def main(argv):
    if len(argv) != 4:
        _emit({"ok": False, "error": "usage"})
        return 2
    path, max_pages, max_chars = argv[1], int(argv[2]), int(argv[3])
    try:
        # Run with -I (no script dir / cwd / env on sys.path); pypdf may live in
        # the user site-packages, which -I also hides, so add only that path.
        import site
        user_site = site.getusersitepackages()
        if user_site not in sys.path:
            sys.path.append(user_site)
        from pypdf import PdfReader
    except Exception:
        _emit({"ok": False, "error": "pypdf_unavailable"})
        return 0
    try:
        reader = PdfReader(path, strict=False)
    except Exception as exc:
        _emit({"ok": False, "error": "unreadable", "detail": type(exc).__name__})
        return 0
    encrypted = bool(reader.is_encrypted)
    if encrypted:
        # Owner-password-only PDFs open with an empty user password; anything
        # else is refused rather than guessed at.
        try:
            if not reader.decrypt(""):
                _emit({"ok": False, "error": "encrypted", "encrypted": True})
                return 0
        except Exception:
            _emit({"ok": False, "error": "encrypted", "encrypted": True})
            return 0
    try:
        total = len(reader.pages)
    except Exception as exc:
        _emit({"ok": False, "error": "unreadable", "detail": type(exc).__name__})
        return 0
    if total == 0:
        _emit({"ok": False, "error": "no_pages", "pages": 0})
        return 0
    if total > max_pages:
        _emit({"ok": False, "error": "too_many_pages", "pages": total, "encrypted": encrypted})
        return 0
    results, chars = [], 0
    for number in range(1, total + 1):
        try:
            text = reader.pages[number - 1].extract_text() or ""
        except Exception as exc:
            results.append({"page": number, "status": "error", "detail": type(exc).__name__, "text": ""})
            continue
        text = text.replace("\x00", "").strip()
        chars += len(text)
        if chars > max_chars:
            _emit({"ok": False, "error": "too_much_text", "pages": total, "encrypted": encrypted})
            return 0
        results.append({"page": number, "status": "ok" if text else "empty", "text": text})
    _emit({"ok": True, "pages": total, "encrypted": encrypted, "page_results": results})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
