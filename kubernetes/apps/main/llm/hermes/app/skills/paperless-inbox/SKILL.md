---
name: paperless-inbox
description: Use when asked to file, save, archive or put a document (a PDF, scan, image or office file from chat, mail or anywhere) in Paperless, or to read or analyse such a file. Covers where files are, how to file one, and how to find it afterwards.
---

# Files and Paperless

Your terminal and file tools run in the sandbox. Every file you receive (a chat upload, a
mail attachment, a download) is copied there under `~/.hermes/cache/documents/`.

## Read or analyse a file

Work on it in the sandbox with the tools there (python3, jq, ripgrep). There is no
network, so nothing can be installed. For a document already in Paperless, its OCR text
from the Paperless tools is usually the quickest read.

## File it in Paperless

Only when asked, and only the file you were asked to file:

1. Copy it into `~/to-paperless/` with a clear name, keeping its extension, for example
   `cp ~/.hermes/cache/documents/abc.pdf ~/to-paperless/2026-12-invoice-edf.pdf`.
2. Paperless checks the folder every minute, imports the file, runs OCR and tags it
   `hermes`; the file then leaves the folder. A file still there after a few minutes
   was not imported: say so.
3. Find the new document with the Paperless tools (search by title or the `hermes` tag)
   and give its title and link.

Never delete or move other files in `~/to-paperless/`, and never use it as storage.
