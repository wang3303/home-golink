---
name: golink
description: >-
  Manage home LAN go/ short links (add, update, list, search, delete) on a
  home-golink server. Use when the user says things like "add go/xxx → URL",
  "make a go link", "what go links do I have", "delete go/xxx", or asks where
  a go/ link points. Don't use for public URL shorteners (bit.ly etc.).
---

# go/ link management

The home-golink server exposes a small JSON API. The base URL defaults to
`http://go` and can be overridden with the `GOLINK_URL` environment variable
(e.g. `http://192.168.1.10` if `go` does not resolve on this machine).

```bash
GL="${GOLINK_URL:-http://go}"
```

## Operations

| Task | Command |
|---|---|
| List all | `curl -sS "$GL/api/links"` |
| Get one | `curl -sS "$GL/api/links" \| python3 -c 'import json,sys; print([l for l in json.load(sys.stdin) if l["slug"]=="SLUG"])'` |
| Add / update (upsert) | `curl -sS -X POST "$GL/api/links" -H 'Content-Type: application/json' -d '{"slug":"SLUG","url":"URL","description":"DESC"}'` |
| Delete | `curl -sS -X DELETE "$GL/api/links/SLUG"` |
| Verify redirect | `curl -sS -o /dev/null -w '%{http_code} %{redirect_url}\n' "$GL/SLUG"` |

Build JSON bodies with `python3 -c 'import json; print(json.dumps({...}))'`
when values contain quotes or non-ASCII text, to avoid shell-escaping bugs.

## Rules

- **Slug**: 1–64 chars, `[a-zA-Z0-9._-]`, must start with a letter or digit,
  stored lowercase. Reserved: `api`, `healthz`, `favicon.ico`, `robots.txt`.
- **Upsert overwrites**: POST on an existing slug replaces its URL. If the slug
  already exists with a different URL, tell the user the old target before
  overwriting unless they clearly asked to change it.
- **URL without scheme** gets `http://` prepended by the server.
- **Sub-paths and query strings pass through**: `go/gh/foo?x=1` →
  `<target>/foo?x=1`. No need to create separate links for sub-pages.
- **Delete is permanent**: confirm with the user first.

## Choosing the target URL (reachability)

go/ only redirects; the browser then connects to the target itself.

- Public sites: use the normal URL.
- Services on the go/ server itself: prefer `http://go:PORT` over the LAN IP,
  so the link also works remotely when the server's Tailscale hostname is `go`.
- Other LAN devices (`192.168.x.x`): work at home only. Mention that remote
  access needs Tailscale on that device (use its Tailscale name) or a subnet
  router on the server.

## After changes

Always verify with the redirect check above and report the result as
`go/SLUG → TARGET`. Remind the user to type `http://go/SLUG` the first time in a
browser, otherwise it may be treated as a search query.
