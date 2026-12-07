# Karakeep

Bookmarks. Save from the iOS share sheet, the browser extension, or by asking the
assistant (Karakeep MCP on its gateway). Every bookmark takes the same path.

## AI

- Tags and summaries come from Karakeep itself, on `chatgpt/gpt-6-luna` through
  LiteLLM (its own key, `llm/litellm/app/virtualkeys/karakeep.yaml`). Auto-summary is
  on. Tag style, curated tags and custom prompts are per-user settings
  (User Settings → AI Settings), not env.
- Karakeep tags from the title, description and page text, never from the note.

## Reels and short videos

Instagram, TikTok and YouTube Shorts pages give the crawler nothing to read, so an
n8n flow (`Karakeep → Karakeep: Transcribe Reels`, n8n tag `bookmarks`) adds the
words:

```mermaid
flowchart LR
  K[Karakeep: bookmark crawled] -->|webhook, Bearer token| N[n8n]
  N --> F{reel / TikTok / Short?}
  F -->|no| X[stop]
  F -->|yes, not done yet| C[Cobalt: audio only]
  C --> W[whisper: faster_whisper turbo]
  W -->|speech| P[PATCH description + note]
  W -->|no speech| T
  P --> T[LLM tags: caption, transcript, cover image]
  T --> S[Karakeep summarize]
  C -.->|fails| Q[tag: needs transcript]
```

- The webhook goes to `n8n.automation.svc.cluster.local:8080`, allowed by
  `CRAWLER_ALLOWED_INTERNAL_HOSTNAMES` and the egress rule in the HelmRelease. It is
  configured in Karakeep (User Settings → Webhooks, event `crawled`), not in Git;
  its token is the n8n `Karakeep webhook` credential.
- The transcript goes into the description, which tags and summaries read, and into
  the note in full. The flow replaces Karakeep's AI tags with its own (still marked
  AI) and asks Karakeep for the summary, so the user's prompts and language apply.
- The cover image is the bookmark's banner (`CRAWLER_DOWNLOAD_BANNER_IMAGE`), sent with
  the text to the same vision-capable model, so reels with on-screen text and no
  speech still get useful tags. Turbo is enough for Whisper: the transcript feeds
  tags, search and the summary, not a verbatim record.
- A `transcribed` tag marks done bookmarks; a recrawl does not transcribe twice.
- No video is kept. Automatic video download is off; "Preserve Video" on a bookmark
  still saves one on demand.
