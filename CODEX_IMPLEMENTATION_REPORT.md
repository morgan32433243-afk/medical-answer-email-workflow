# Implementation report

## Delivered

- `medmail/models.py`: typed core model for question, complete Markdown answer, model, timestamp, Discord conversation/thread fields and optional attachment metadata.
- `medmail/render.py`: dependency-free safe Markdown subset renderer (headings, paragraphs, bold, lists, links, inline/fenced code and tables). Input is escaped before markup is emitted.
- `medmail/discord.py`: paragraph-based Discord planner with configurable character limit, table notice and fenced-block integrity protection.
- `medmail/storage.py`: collision-resistant UTC-plus-random IDs, atomic artifact writes, `pending/sent/failed/logs` state folders, explicit failed-job retry and retained failure evidence.
- `medmail/mail.py`: macOS Mail adapter. It is reached only through `send JOB_ID --send`; the AppleScript program and untrusted arguments are passed as separate `osascript` argv values.
- `medmail/cli.py`: `ingest`, `inspect`, `send` (dry-run by default), and `retry-failed` commands.
- `hermes_adapter.py`: project-local, independently executable ingress wrapper; it makes no Hermes configuration changes.
- `examples/synthetic_medical_answer.json`, `tests/test_workflow.py`, `README.md`, `.gitignore`.

No third-party Python packages or virtual environment were needed. Python 3.11 is available at `/Users/morgan/.local/bin/python3.11`; the shell's default `python3` currently resolves to 3.9.6, so use `python3.11` for this MVP's supported runtime.

## Commands actually run

```sh
python3.11 --version
python3.11 -m unittest discover -s tests -v
demo_dir=$(mktemp -d /private/tmp/medical-answer-demo.XXXXXX)
python3.11 -m medmail.cli --data-dir "$demo_dir/data" ingest examples/synthetic_medical_answer.json
python3.11 -m medmail.cli --data-dir "$demo_dir/data" send "$job_id"
```

## Results summary

- `python3.11 --version`: `Python 3.11.15`.
- Initial `unittest` suite: 8 tests passed. Later hardening and Mail-body regressions expanded the final workflow suite to **10/10 passed**. Coverage includes HTML/script escaping, HTML table rendering, long-message bounds, fenced code protection, duplicate ID prevention, failure retention, dry-run no-Mail behavior, Markdown body hand-off, and argv-safe AppleScript parameters.
- Clean synthetic run created `answer.md`, `report.html`, and `metadata.json` under `pending/<job-id>/`.
- The synthetic HTML contained one `<table>` and one escaped `&lt;script&gt;`, with no raw `<script>`.
- The Discord plan was one 117-character message and replaced the table with the HTML attachment notice.
- Dry-run output was `DRY RUN: osascript was not invoked; artifacts remain pending.` No Mail or `osascript` call was made.

## Deployment notes and remaining limitation

- Local sender/recipient configuration contains no password, token, API key, or OAuth secret; Mail.app owns authentication.
- The Hermes plugin and automatic-mail toggle are deployed locally. Mail acceptance and Gmail SMTP acceptance do not prove final delivery to the hospital mailbox.
- The single non-PHI live verification exposed a Mail.app local Outbox cleanup/sync inconsistency after Gmail returned SMTP success; the message was not resent or deleted.

## Operational next step

Use `#醫學 你的問題` in a Discord thread (or `@Hermes #醫學 你的問題` in `#general`). Confirm the hospital mailbox receives the single system test. If the matching Outbox item remains visible, reconcile that Mail.app item before relying on subsequent automatic mail; the workflow will preserve Discord output and artifacts without automatic retry.

## Deployment and automatic-mail verification (2026-12-01)

The user-local Hermes plugin is deployed at `~/.hermes/plugins/medical-answer-export/` (version 0.2.0). It injects the detailed clinical answer context before generation, archives qualifying Discord answers, returns the HTML artifact to the originating thread, and remains fail-open. Automatic mail is restricted to explicit `#醫學`, `#medical`, `/medmail`, or `[medmail]` markers; keyword-only clinical detection never mails. Deterministic job IDs and `pending → submitting → submitted/failed` state transitions prevent automatic replay and ambiguous retries.

Verification performed:

- Plugin suite: **13/13 passed** using the actual Hermes runtime.
- Workflow suite: **10/10 passed**; `compileall`, `git diff --check`, plist validation, and dry-run no-`osascript` behavior passed.
- Mail preflight confirmed the configured Gmail and hospital accounts are enabled and Outbox was zero before the test.
- Exactly one new non-PHI live test job was handed to Mail: `hermes-961ef8626b65d085443d28bd323dfa4e`; artifacts exist and state is `submitted`.
- Unified Mail logs show successful Gmail OAuth, accepted `MAIL FROM` and `RCPT TO`, and Gmail SMTP `250 2.0.0` after message DATA. Mail's Sent mailbox contains one matching item.
- Mail.app nevertheless retained one matching local Outbox item after SMTP acceptance. It was not deleted or resent. This is recorded as a local post-send cleanup/sync inconsistency; final hospital delivery was not inferred solely from Mail hand-off.

The non-secret deployment settings now live in Hermes' standard `~/.hermes/.env`, not as custom LaunchAgent fields: `MEDMAIL_AUTO_SEND=1` and `MEDMAIL_CONFIG` pointing to the local, Git-ignored configuration file. This avoids losing the settings when the standard gateway service definition is refreshed. `submitted` means Mail hand-off/SMTP acceptance evidence, not final recipient delivery. Any Mail failure preserves Discord output and artifacts and is never automatically retried.

### Final gateway verification after graceful restart

- launchd reported the gateway running as PID `48757`, started on 2026-12-01 at 16:16:07.
- The gateway log recorded Discord reconnecting as `hermes#8472` at 16:16:12.
- A targeted inspection of that exact process confirmed `MEDMAIL_AUTO_SEND=1` and the expected `MEDMAIL_CONFIG` path were present. No credential values were printed or copied.
- Hermes' plugin CLI reported the user-local `medical-answer-export` plugin as `enabled`, version `0.2.0`.
- A fresh `PluginManager.discover_and_load(force=True)` loaded the plugin with `enabled=True`, source `user`, and no load error. Both `pre_llm_call` and `transform_llm_output` were registered.
- Post-restart verification reran the plugin suite (**13/13 passed**) and workflow suite (**10/10 passed**). The workflow dry-run explicitly confirmed that `osascript` was not invoked, so this deployment check sent no email.

### Actual Discord usage

- In an existing thread: `#醫學 你的問題`
- In `#general`: `@Hermes #醫學 你的問題`
- Equivalent explicit mail markers are `#medical`, `[medmail]`, and `/medmail`.
- An explicit marker requests the detailed medical format, local Markdown/HTML artifacts, an HTML attachment in the originating Discord thread, and one automatic Mail hand-off when all safeguards pass.
- A medical question detected only by conservative clinical keywords receives the detailed format and artifacts but is **not emailed**.
- Replayed hooks or gateway restarts do not resend the same question/answer pair because the job ID is deterministic and existing terminal/intermediate states are not automatically retried.
- Mail failure or an ambiguous hand-off does not suppress the Discord answer and does not trigger an automatic retry. The retained artifacts and state must be reviewed before any manual resend.

## Earlier independent review

A separate review found and fixed two hardening gaps before acceptance:

- User-supplied `job_id` values are now restricted to a short safe character set, preventing `/`, `..`, and path traversal.
- Inline Markdown is now tokenized before HTML generation, so formatting markers inside a URL cannot rewrite an already-generated `href` attribute.

Two regression tests were added. Independent verification then ran:

```sh
python3.11 -m unittest discover -s tests -v
python3.11 -m compileall -q medmail hermes_adapter.py tests
git diff --check
```

Final result: **10 tests passed**. A fresh synthetic dry-run independently confirmed all three artifacts exist, status remains `pending`, `sent/` and `failed/` remain empty, the report contains a real `<table>`, raw `<script>` is absent, and escaped script text is present. A source scan found no embedded API keys, tokens, passwords, or secrets. No email was sent and no active Hermes configuration was changed.
