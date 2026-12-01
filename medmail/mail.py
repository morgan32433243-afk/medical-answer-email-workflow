from __future__ import annotations

import json, os, subprocess
from pathlib import Path


APPLESCRIPT = '''on run argv
set recipientAddress to item 1 of argv
set senderAddress to item 2 of argv
set subjectText to item 3 of argv
set bodyText to item 4 of argv
set htmlPath to item 5 of argv
set markdownPath to item 6 of argv
tell application "Mail"
  set senderFound to false
  repeat with mailAccount in every account
    try
      if enabled of mailAccount then
        try
          if (user name of mailAccount as text) is senderAddress then set senderFound to true
        end try
        repeat with accountAddress in (email addresses of mailAccount)
          if (accountAddress as text) is senderAddress then set senderFound to true
        end repeat
      end if
    end try
  end repeat
  if senderFound is false then error "Requested sender is not configured and enabled in Mail"
  if (count of messages of outbox) is not 0 then error "Mail Outbox is not empty; refusing duplicate-risk hand-off"
  set outgoingMessage to make new outgoing message with properties {subject:subjectText, content:(bodyText & return & return), visible:false}
  tell outgoingMessage
    make new to recipient at end of to recipients with properties {address:recipientAddress}
    set sender of outgoingMessage to senderAddress
    make new attachment with properties {file name:(POSIX file htmlPath)} at after the last paragraph
    make new attachment with properties {file name:(POSIX file markdownPath)} at after the last paragraph
    send
  end tell
  return "accepted"
end tell
end run'''


def load_config(path: str | None = None) -> dict[str, str]:
    path = path or os.environ.get("MEDMAIL_CONFIG")
    if path: return json.loads(Path(path).read_text(encoding="utf-8"))
    recipient = os.environ.get("MEDMAIL_RECIPIENT", "")
    sender = os.environ.get("MEDMAIL_SENDER", "")
    return {"recipient": recipient, "sender": sender}


class MacOSMailAdapter:
    def __init__(self, runner=subprocess.run): self.runner = runner

    def send(self, *, recipient: str, sender: str, subject: str, html_path: Path, markdown_path: Path) -> str:
        if not recipient: raise ValueError("recipient is required in local config or MEDMAIL_RECIPIENT")
        if not sender: raise ValueError("sender is required in local config or MEDMAIL_SENDER")
        body = markdown_path.read_text(encoding="utf-8")
        if len(body.strip()) < 2: raise ValueError("message body is empty")
        if not html_path.is_file(): raise FileNotFoundError(html_path)
        # Script and all values are separate argv entries; untrusted values are never interpolated into AppleScript.
        result = self.runner(["osascript", "-e", APPLESCRIPT, recipient, sender, subject, body, str(html_path), str(markdown_path)], check=True, capture_output=True, text=True)
        return ((getattr(result, "stdout", "") or "accepted").strip())
