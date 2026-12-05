#!/usr/bin/env python3
"""Lightweight LAN Go-Link server (zero external dependencies)."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sqlite3
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

SLUG_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$")
RESERVED_SLUGS = {"api", "healthz", "favicon.ico", "robots.txt"}


class LinkStore:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS links (
                    slug TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    clicks INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def list_links(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT slug, url, description, clicks, created_at, updated_at "
                "FROM links ORDER BY clicks DESC, slug ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_link(self, slug: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT slug, url, description, clicks, created_at, updated_at "
                "FROM links WHERE slug = ?",
                (slug.lower(),),
            ).fetchone()
            return dict(row) if row else None

    def upsert_link(self, slug: str, url: str, description: str = "") -> dict:
        slug_norm = slug.strip().lower()
        if not SLUG_RE.match(slug_norm):
            raise ValueError("短链名称只能包含字母、数字、点、下划线和短横线（1-64位）")
        if slug_norm in RESERVED_SLUGS:
            raise ValueError(f"'{slug_norm}' 为保留名称，请换一个")

        url_clean = url.strip()
        if not url_clean:
            raise ValueError("目标网址不能为空")
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url_clean):
            url_clean = "http://" + url_clean

        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO links (slug, url, description, clicks, created_at, updated_at)
                VALUES (?, ?, ?, 0, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    url = excluded.url,
                    description = excluded.description,
                    updated_at = excluded.updated_at
                """,
                (slug_norm, url_clean, description.strip(), now, now),
            )
            conn.commit()
        return self.get_link(slug_norm)  # type: ignore[return-value]

    def delete_link(self, slug: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM links WHERE slug = ?", (slug.lower(),))
            conn.commit()
            return cur.rowcount > 0

    def increment_clicks(self, slug: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE links SET clicks = clicks + 1 WHERE slug = ?",
                (slug.lower(),),
            )
            conn.commit()


def build_redirect_url(base_url: str, extra_path: str, query: str) -> str:
    target = base_url
    if extra_path:
        target = target.rstrip("/") + "/" + extra_path.lstrip("/")
    if query:
        sep = "&" if "?" in target else "?"
        target = f"{target}{sep}{query}"
    return target


def render_home_html(prefill_slug: str = "", edit_link: dict | None = None) -> str:
    slug_val = html.escape(edit_link["slug"] if edit_link else prefill_slug)
    url_val = html.escape(edit_link["url"] if edit_link else "")
    desc_val = html.escape(edit_link["description"] if edit_link else "")
    banner = ""
    if prefill_slug and not edit_link:
        banner = (
            f'<div class="banner">短链 <code>go/{html.escape(prefill_slug)}</code> '
            f'还不存在，填写目标地址即可立即创建。</div>'
        )
    elif edit_link:
        banner = (
            f'<div class="banner">正在编辑 <code>go/{html.escape(edit_link["slug"])}</code></div>'
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>go/ 局域网短链</title>
  <style>
    :root {{
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0ea5e9;
      --danger: #f87171;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .wrap {{ max-width: 860px; margin: 0 auto; padding: 32px 16px 64px; }}
    h1 {{ margin: 0 0 6px; font-size: 28px; display: flex; align-items: center; gap: 10px; }}
    h1 span {{ color: var(--accent); }}
    .sub {{ color: var(--muted); margin: 0 0 24px; font-size: 14px; }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
      margin-bottom: 20px;
    }}
    .banner {{
      background: rgba(56, 189, 248, 0.14);
      border: 1px solid rgba(56, 189, 248, 0.4);
      color: #e0f2fe;
      padding: 10px 14px;
      border-radius: 8px;
      margin-bottom: 16px;
      font-size: 14px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: 180px 1fr;
      gap: 12px;
    }}
    @media (max-width: 640px) {{
      .grid {{ grid-template-columns: 1fr; }}
    }}
    label {{ display: block; font-size: 13px; color: var(--muted); margin-bottom: 4px; }}
    input {{
      width: 100%;
      padding: 10px 12px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: #0f172a;
      color: var(--text);
      font-size: 14px;
    }}
    input:focus {{ outline: none; border-color: var(--accent); }}
    .row {{ margin-top: 12px; display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
    button {{
      padding: 10px 18px;
      border-radius: 8px;
      border: none;
      background: var(--accent);
      color: #082f49;
      font-weight: 600;
      font-size: 14px;
      cursor: pointer;
    }}
    button:hover {{ background: var(--accent-hover); }}
    button.ghost {{
      background: transparent;
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 6px 10px;
      font-size: 12px;
    }}
    button.ghost:hover {{ color: var(--text); border-color: var(--muted); }}
    button.danger {{
      background: transparent;
      color: var(--danger);
      border: 1px solid rgba(248, 113, 113, 0.35);
      padding: 6px 10px;
      font-size: 12px;
    }}
    button.danger:hover {{ background: rgba(248, 113, 113, 0.12); }}
    #msg {{ font-size: 13px; color: var(--accent); }}
    #msg.err {{ color: var(--danger); }}
    .toolbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 14px;
      flex-wrap: wrap;
    }}
    .toolbar input {{ max-width: 280px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--border); vertical-align: middle; }}
    th {{ color: var(--muted); font-weight: 500; font-size: 12px; text-transform: uppercase; }}
    a.slug {{
      color: var(--accent);
      font-weight: 600;
      text-decoration: none;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    }}
    a.slug:hover {{ text-decoration: underline; }}
    .url {{
      color: var(--muted);
      font-size: 13px;
      word-break: break-all;
      max-width: 360px;
    }}
    .desc {{ color: #cbd5e1; font-size: 12px; }}
    .clicks {{ color: var(--muted); font-variant-numeric: tabular-nums; width: 64px; }}
    .actions {{ white-space: nowrap; display: flex; gap: 6px; }}
    .empty {{ text-align: center; color: var(--muted); padding: 28px 0; }}
    code {{
      background: rgba(148, 163, 184, 0.15);
      padding: 2px 6px;
      border-radius: 4px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <h1><span>go/</span> 局域网短链</h1>
    <p class="sub">输入 <code>http://go/名称</code> 快速跳转；访问 <code>http://go/名称+</code> 可编辑已有链接。</p>

    <div class="card">
      {banner}
      <form id="linkForm">
        <div class="grid">
          <div>
            <label for="slug">短链名 (go/xxx)</label>
            <input id="slug" name="slug" placeholder="例如: router" value="{slug_val}" required />
          </div>
          <div>
            <label for="url">目标网址</label>
            <input id="url" name="url" placeholder="例如: http://192.168.1.1" value="{url_val}" required />
          </div>
        </div>
        <div class="row">
          <input id="desc" name="description" placeholder="备注（可选，例如：家庭路由器后台）" value="{desc_val}" style="flex:1; min-width: 220px;" />
          <button type="submit">保存短链</button>
          <span id="msg"></span>
        </div>
      </form>
    </div>

    <div class="card">
      <div class="toolbar">
        <strong>全部短链 (<span id="count">0</span>)</strong>
        <input id="search" placeholder="搜索短链名、网址或备注..." />
      </div>
      <div id="listWrap"></div>
    </div>
  </div>

  <script>
    let allLinks = [];
    const form = document.getElementById('linkForm');
    const msg = document.getElementById('msg');
    const slugInput = document.getElementById('slug');
    const urlInput = document.getElementById('url');
    const descInput = document.getElementById('desc');
    const searchInput = document.getElementById('search');

    function esc(s) {{
      return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
    }}

    function render() {{
      const q = searchInput.value.trim().toLowerCase();
      const filtered = allLinks.filter(item =>
        !q ||
        item.slug.toLowerCase().includes(q) ||
        item.url.toLowerCase().includes(q) ||
        (item.description || '').toLowerCase().includes(q)
      );
      document.getElementById('count').textContent = filtered.length;
      const wrap = document.getElementById('listWrap');
      if (!filtered.length) {{
        wrap.innerHTML = '<div class="empty">还没有短链，在上方添加一个吧。</div>';
        return;
      }}
      wrap.innerHTML = `
        <table>
          <thead>
            <tr>
              <th>短链</th>
              <th>目标地址</th>
              <th>点击</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            ${{filtered.map(item => `
              <tr>
                <td><a class="slug" href="/${{encodeURIComponent(item.slug)}}" target="_blank">go/${{esc(item.slug)}}</a></td>
                <td>
                  <div class="url">${{esc(item.url)}}</div>
                  ${{item.description ? `<div class="desc">${{esc(item.description)}}</div>` : ''}}
                </td>
                <td class="clicks">${{item.clicks}}</td>
                <td>
                  <div class="actions">
                    <button class="ghost" type="button" onclick='fillEdit(${{JSON.stringify(item)}})'>编辑</button>
                    <button class="danger" type="button" onclick='delLink(${{JSON.stringify(item.slug)}})'>删除</button>
                  </div>
                </td>
              </tr>
            `).join('')}}
          </tbody>
        </table>`;
    }}

    function fillEdit(item) {{
      slugInput.value = item.slug;
      urlInput.value = item.url;
      descInput.value = item.description || '';
      urlInput.focus();
      window.scrollTo({{ top: 0, behavior: 'smooth' }});
    }}

    async function loadLinks() {{
      const res = await fetch('/api/links');
      allLinks = await res.json();
      render();
    }}

    async function delLink(slug) {{
      if (!confirm('确认删除 go/' + slug + ' ?')) return;
      const res = await fetch('/api/links/' + encodeURIComponent(slug), {{ method: 'DELETE' }});
      if (res.ok) {{
        await loadLinks();
      }}
    }}

    form.addEventListener('submit', async (e) => {{
      e.preventDefault();
      msg.className = '';
      msg.textContent = '保存中...';
      const res = await fetch('/api/links', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{
          slug: slugInput.value,
          url: urlInput.value,
          description: descInput.value
        }})
      }});
      const data = await res.json();
      if (!res.ok) {{
        msg.className = 'err';
        msg.textContent = data.error || '保存失败';
        return;
      }}
      msg.textContent = '已保存 go/' + data.slug;
      slugInput.value = '';
      urlInput.value = '';
      descInput.value = '';
      if (location.search || location.pathname !== '/') {{
        history.replaceState(null, '', '/');
      }}
      await loadLinks();
    }});

    searchInput.addEventListener('input', render);
    loadLinks();
  </script>
</body>
</html>"""


class GoLinkHandler(BaseHTTPRequestHandler):
    store: LinkStore  # injected on subclass

    def log_message(self, format: str, *args) -> None:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{ts}] {self.client_address[0]} - {format % args}", flush=True)

    def _send_json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, html_body: str) -> None:
        body = html_body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if path == "/healthz":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return

        if path == "/favicon.ico":
            self.send_response(HTTPStatus.NO_CONTENT)
            self.end_headers()
            return

        if path == "/api/links":
            self._send_json(HTTPStatus.OK, self.store.list_links())
            return

        if path == "/" or path == "":
            new_slug = (qs.get("new") or [""])[0]
            edit_slug = (qs.get("edit") or [""])[0]
            edit_link = self.store.get_link(edit_slug) if edit_slug else None
            self._send_html(HTTPStatus.OK, render_home_html(new_slug, edit_link))
            return

        # Split first path segment as slug, rest as extra_path
        stripped = path.lstrip("/")
        parts = stripped.split("/", 1)
        raw_slug = parts[0]
        extra_path = parts[1] if len(parts) > 1 else ""

        # Support go/<slug>+ to edit/inspect the link
        if raw_slug.endswith("+") and not extra_path:
            slug = raw_slug[:-1]
            link = self.store.get_link(slug)
            if link:
                self._send_html(HTTPStatus.OK, render_home_html(edit_link=link))
            else:
                self._redirect(f"/?new={quote(slug)}")
            return

        link = self.store.get_link(raw_slug)
        if not link:
            self._redirect(f"/?new={quote(raw_slug)}")
            return

        self.store.increment_clicks(link["slug"])
        target = build_redirect_url(link["url"], extra_path, parsed.query)
        self._redirect(target)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/links":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return

        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 65536:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid request body"})
            return

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid JSON"})
            return

        slug = str(payload.get("slug", ""))
        url = str(payload.get("url", ""))
        desc = str(payload.get("description", ""))
        try:
            link = self.store.upsert_link(slug, url, desc)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        self._send_json(HTTPStatus.OK, link)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if not parsed.path.startswith("/api/links/"):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        slug = unquote(parsed.path[len("/api/links/") :])
        deleted = self.store.delete_link(slug)
        if not deleted:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
            return
        self._send_json(HTTPStatus.OK, {"deleted": slug})


def main() -> None:
    parser = argparse.ArgumentParser(description="Home LAN Go-Link Server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=80, help="Port to listen on (default: 80)")
    parser.add_argument(
        "--db",
        default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "golinks.db"),
        help="SQLite database path",
    )
    args = parser.parse_args()

    store = LinkStore(args.db)
    handler_cls = type("BoundGoLinkHandler", (GoLinkHandler,), {"store": store})
    server = ThreadingHTTPServer((args.host, args.port), handler_cls)
    print(f"Go-Link server listening on http://{args.host}:{args.port} (db: {args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
