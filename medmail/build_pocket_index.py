"""Build a private page-level SQLite FTS index; requires pypdf."""
import argparse
import os
import sqlite3
import tempfile
from pathlib import Path
from pypdf import PdfReader

def build(pdf, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp = tempfile.mkstemp(prefix='.pocket-', dir=destination.parent)
    os.close(fd)
    try:
        db = sqlite3.connect(temp)
        try:
            db.execute('CREATE VIRTUAL TABLE pages USING fts5(page UNINDEXED, body)')
            reader = PdfReader(str(pdf))
            for number, page in enumerate(reader.pages, 1):
                db.execute('INSERT INTO pages(page, body) VALUES (?, ?)', (number, page.extract_text() or ''))
            db.commit()
        finally:
            db.close()
        os.chmod(temp, 0o600)
        os.replace(temp, destination)
        return len(reader.pages)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('pdf')
    parser.add_argument('destination')
    args = parser.parse_args()
    print('Indexed pages:', build(args.pdf, args.destination))
