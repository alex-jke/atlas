---
id: lesson.idle-cache-expiry
kind: lesson
title: A large session is expensive to resume after a long break
scope: public
tags: [tokens, caching]
confidence: tested
verified: 2026-12-23
source: Atlas authors: daily use in several projects
---
The prompt cache expires (after five minutes or an hour, depending on how the session writes it). The next call then writes the whole context
again, at more than the normal input price. Before a long break write the handover; afterwards start fresh.
