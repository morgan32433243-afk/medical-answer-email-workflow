from __future__ import annotations

import argparse, json, sys
from pathlib import Path

from .discord import plan_messages
from .mail import MacOSMailAdapter, load_config
from .models import AnswerJob
from .storage import JobStore


def _store(args): return JobStore(args.data_dir)
def _show_plan(store, job_id, limit):
    data = store.metadata(job_id); messages = plan_messages((store.locate(job_id)[1] / "answer.md").read_text(encoding="utf-8"), limit)
    print("job_id:", job_id); print("status:", data["status"]); print("discord_messages:", len(messages))
    for n, msg in enumerate(messages, 1): print("\n--- Discord %d/%d (%d chars) ---\n%s" % (n, len(messages), len(msg), msg))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="medmail")
    parser.add_argument("--data-dir", default="data")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest"); ingest.add_argument("input_json"); ingest.add_argument("--limit", type=int, default=1900)
    inspect = sub.add_parser("inspect"); inspect.add_argument("job_id"); inspect.add_argument("--limit", type=int, default=1900)
    send = sub.add_parser("send"); send.add_argument("job_id"); send.add_argument("--config"); send.add_argument("--dry-run", action="store_true", default=True); send.add_argument("--send", action="store_true")
    retry = sub.add_parser("retry-failed"); retry.add_argument("job_id")
    backfill = sub.add_parser("obsidian-backfill"); backfill.add_argument("--vault"); backfill.add_argument("--skip-job", action="append", default=[])
    args = parser.parse_args(argv); store = _store(args)
    if args.command == "ingest":
        job = AnswerJob.from_mapping(json.loads(Path(args.input_json).read_text(encoding="utf-8"))); job_id = store.create(job); _show_plan(store, job_id, args.limit); return 0
    if args.command == "inspect": _show_plan(store, args.job_id, args.limit); return 0
    if args.command == "retry-failed": print(store.retry(args.job_id)); return 0
    if args.command == "obsidian-backfill":
        from .obsidian import backfill as run_backfill
        for job_id, result in run_backfill(Path(args.data_dir), vault=Path(args.vault).expanduser() if args.vault else None, skip_jobs=args.skip_job):
            print(job_id, result)
        return 0
    if args.command == "send":
        state, folder = store.locate(args.job_id)
        if state != "pending": raise ValueError("only pending jobs can be sent")
        if not args.send:
            print("DRY RUN: osascript was not invoked; artifacts remain pending."); return 0
        config = load_config(args.config); data = store.metadata(args.job_id)
        try:
            folder = store.move(args.job_id, "submitting")
            MacOSMailAdapter().send(recipient=config.get("recipient", ""), sender=config.get("sender", ""), subject="Medical answer: " + data["question"], html_path=folder / "report.html", markdown_path=folder / "answer.md")
            store.move(args.job_id, "submitted"); print("Mail accepted the job; final delivery is not yet proven.")
        except Exception as exc:
            store.fail(args.job_id, "Mail hand-off failed or became ambiguous: " + str(exc)); raise
        return 0

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception as exc: print("error:", exc, file=sys.stderr); raise SystemExit(1)
