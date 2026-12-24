---
description: Send your text to a fresh session in a project (a hook does it without a model call)
argument-hint: PROJECT what the session should do
---
The user typed /to, but the hook hooks/send_to_project.py did not catch it. Do not work on the text yourself. The first
word is the project, the rest is the text. Start the session with
`bin/atlas spawn PROJECT --name PROJECT-<month><day>-<hour><minute> --prompt "Message from the user: TEXT"` and tell the
user in one line that the hook did not run and which session started.

$ARGUMENTS
