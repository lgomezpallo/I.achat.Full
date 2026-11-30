"""Server-rendered read-only pages for expiring share links.

Conversation text is untrusted data: it is escaped and rendered as plain text,
never as Markdown or HTML. The page carries no session, owner identity, scripts
or model calls, and is intended for a short-lived public link.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#10151e;color:#f0f3fb;font:15px/1.6 system-ui,-apple-system,sans-serif}
main{max-width:820px;margin:0 auto;padding:28px 18px 60px}
h1{font-size:22px;margin:0 0 4px;overflow-wrap:anywhere}
p.meta{color:#aab6cb;font-size:12px;margin:0 0 26px}
article{margin:0 0 22px;padding:14px 16px;border:1px solid #303949;border-radius:14px;background:#181f2b}
article.user{background:#22304a}
h2{font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:#aab6cb;margin:0 0 8px}
.body{white-space:pre-wrap;overflow-wrap:anywhere}
.sources{margin-top:12px;padding-top:10px;border-top:1px solid #303949;font-size:12px}
.sources a{color:#9dbbff;overflow-wrap:anywhere}
footer{color:#8897af;font-size:12px;margin-top:30px}
"""


def _sources_html(sources: object) -> str:
    if not isinstance(sources, list):
        return ""
    items: list[str] = []
    for source in sources[:10]:
        if not isinstance(source, dict):
            continue
        url = source.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        title = source.get("title") if isinstance(source.get("title"), str) else url
        items.append(
            '<li><a href="' + escape(url, quote=True)
            + '" rel="noopener noreferrer nofollow">' + escape(title) + "</a></li>"
        )
    if not items:
        return ""
    return '<div class="sources">Fuentes recuperadas:<ul>' + "".join(items) + "</ul></div>"


def render_share_page(title: str, history: list[dict], expires_at: int,
                     message_only: bool = False) -> str:
    expires = datetime.fromtimestamp(expires_at, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    kind = "Mensaje compartido" if message_only else "Conversación compartida"
    blocks: list[str] = []
    for message in history:
        role = "user" if message.get("role") == "user" else "assistant"
        who = "Vos" if role == "user" else "IAchat"
        content = str(message.get("content", ""))
        sources = message.get("web_sources") if role == "assistant" else None
        blocks.append(
            '<article class="' + role + '"><h2>' + who + '</h2>'
            '<div class="body">' + escape(content) + "</div>"
            + _sources_html(sources) + "</article>"
        )
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex, nofollow">'
        "<title>" + escape(title) + " · IAchat</title><style>" + _STYLE + "</style></head><body><main>"
        "<h1>" + escape(title) + "</h1>"
        '<p class="meta">' + kind + " en modo lectura · el enlace vence el "
        + escape(expires) + "</p>"
        + "".join(blocks)
        + "<footer>Enlace de sólo lectura generado desde IAchat. Su autor puede revocarlo "
        "en cualquier momento.</footer></main></body></html>"
    )
