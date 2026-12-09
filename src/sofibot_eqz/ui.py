"""Shared look of the portal pages: header, navigation by role and the Datasofi style."""
from html import escape

from fastapi import Request
from fastapi.responses import HTMLResponse

from . import auth
from .identity import ROLE_ADMIN, ROLE_REVIEWER, Identity, from_session


def user(request: Request) -> Identity | None:
    """The signed-in user (Entra ID or local account), or None when the portal has no per-user sign-in."""
    current = auth.current_user(request)
    return None if current is None else from_session(current)


def page(request: Request, title: str, body: str, *, active: str = "", status: int = 200) -> HTMLResponse:
    who = user(request)
    links = [("explore", "/explore", "Explorar"), ("informes", "/informes", "Informes"),
             ("consultas", "/consultas", "Consultas"), ("conectar", "/conectar", "Conectar tu IA")]
    if who is not None and ROLE_REVIEWER in who.roles:
        links.append(("revision", "/revision", "Revisión"))
    if who is not None and ROLE_ADMIN in who.roles:
        links.append(("admin", "/admin", "Administración"))
    nav = "".join(f'<a href="{href}"{" aria-current=page" if key == active else ""}>{label}</a>'
                  for key, href, label in links)
    account = ""
    if who is not None:
        local = ' <span class="tag">cuenta local</span>' if who.via == "local" else ""
        account = (f'<span class="who">{escape(who.name or who.email)}{local}</span>'
                   '<a href="/auth/logout">Cerrar sesión</a>')
    if who is not None and ROLE_ADMIN in who.roles and active != "admin":
        body = pending_notice() + body
    html = (SHELL.replace("{title}", escape(title)).replace("{nav}", nav).replace("{account}", account)
            .replace("{body}", body))
    return HTMLResponse(html, status)


def pending_notice() -> str:
    """For administrators: a line while something essential is still to configure (SQL Server, Entra ID)."""
    from .settings_check import pending

    required = [item["area"] for item in pending() if item["required"]]
    if not required:
        return ""
    return (f'<p class="notice">Falta por configurar: {escape(", ".join(required))}. '
            '<a href="/admin#pendiente">Ver qué falta y cómo completarlo</a>.</p>')


def notice(text: str) -> str:
    return f'<p class="notice">{escape(text)}</p>'


STYLE = """
:root{--blue:#2C3968;--orange:#D16B1B;--cyan:#279CDB;--teal:#5DAEAB;--line:#dfe5ee;--soft:#566173;--bg:#f4f7fb}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--blue);font:15px/1.55 Roboto,Arial,sans-serif}
header{background:var(--blue);color:#fff;padding:12px 24px;display:flex;flex-wrap:wrap;gap:8px 20px;align-items:center}
header .brand{font-size:19px;font-weight:500;margin-right:12px;color:#fff;text-decoration:none}
header nav{display:flex;flex-wrap:wrap;gap:4px;flex:1}header nav a,header .account a{color:#fff;text-decoration:none;padding:6px 10px;border-radius:8px}
header nav a[aria-current]{background:rgba(255,255,255,.16)}header nav a:hover,header .account a:hover{background:rgba(255,255,255,.1)}
header .account{display:flex;gap:8px;align-items:center;font-size:14px}.who{opacity:.85}
main{max-width:1120px;margin:auto;padding:24px 16px 48px}h1{font-size:24px;margin:4px 0 8px}h2{font-size:18px;margin:28px 0 10px}
h3{font-size:16px;margin:18px 0 6px}p{margin:6px 0 10px}.meta{color:var(--soft);font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.card{background:#fff;border:1px solid var(--line);border-top:4px solid var(--orange);border-radius:14px;padding:20px}
.card.big{border-top-width:6px;padding:26px}.card h2,.card h3{margin-top:0}.card.off{border-top-color:var(--line);opacity:.8}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:center}
a.button,button{font:inherit;font-weight:500;padding:8px 14px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--blue);cursor:pointer;text-decoration:none;display:inline-block}
a.button.primary,button.primary{background:var(--blue);border-color:var(--blue);color:#fff}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);font-size:14px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}th{background:#f8fafd}
td.num{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}
pre{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;font-size:13px;max-height:520px}
code{background:#eef2f8;border-radius:4px;padding:1px 4px;font-size:90%}pre code{background:none;padding:0}
.notice{background:#fff;border-left:4px solid var(--orange);padding:8px 12px}
.ok{color:#2e7d4f;font-weight:500}.bad{color:#b3261e;font-weight:500}.warn{color:var(--orange);font-weight:500}
.tag{display:inline-block;font-size:12px;padding:1px 8px;border-radius:10px;background:#eef2f8;color:var(--blue);margin-left:6px}
.tag.mine{background:var(--teal);color:#fff}.tag.total{background:#D16B1B;color:#fff}
form.inline{display:inline;margin:0}.stack label{display:block;margin:8px 0}.stack input:not([type=radio]):not([type=checkbox]){display:block;max-width:360px;width:100%;margin-top:4px}
.checks{display:flex;flex-wrap:wrap;gap:4px 16px;margin:4px 0 4px 24px}.checks .check{margin:0}
.qr{display:inline-block;background:#fff;padding:12px;border:1px solid var(--line);border-radius:8px}code.once{font-size:17px;padding:4px 8px}
form.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px}
fieldset{border:1px solid var(--line);border-radius:8px;padding:8px 10px;margin:0}legend{font-size:13px;color:var(--soft)}
label{display:block;font-size:14px}select,input[type=text],input[type=month],input[type=number]{font:inherit;width:100%;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:#fff}
.doc{background:#fff;border:1px solid var(--line);border-radius:12px;padding:8px 28px 24px}.doc table{font-size:13px}
.doc h1{font-size:24px;margin-top:18px}.doc h2{border-bottom:1px solid var(--line);padding-bottom:4px}
details{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:12px 0}
summary{cursor:pointer;font-weight:500}h4{font-size:14px;margin:14px 0 4px}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--orange);outline-offset:2px}
.notice.ok-notice{border-left-color:#2e7d4f}.notice.bad-notice{border-left-color:#b3261e}
.waiting{display:flex;align-items:center;gap:10px;margin:12px 0;padding:10px 14px;background:#fff;border:1px solid var(--line);border-left:4px solid var(--cyan);border-radius:8px;font-weight:500}
.spinner{flex:none;width:20px;height:20px;border:3px solid var(--line);border-top-color:var(--cyan);border-radius:50%;animation:spin .8s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.spinner{animation-duration:2.5s}}
"""

# Links and forms with data-wait: while the next page loads (a connection test can take seconds),
# a spinning wheel and the text, and the buttons disabled so nobody clicks twice.
WAIT_SCRIPT = """<script>
(function () {
  function wait(element, text) {
    var box = document.createElement("p");
    box.className = "waiting";
    box.setAttribute("role", "status");
    box.innerHTML = '<span class="spinner" aria-hidden="true"></span>';
    box.appendChild(document.createTextNode(text));
    var place = element.closest(".actions") || element;
    place.insertAdjacentElement("afterend", box);
    setTimeout(function () {  // after the browser has taken the form data, submitter included
      var form = element.tagName === "FORM" ? element : null;
      (form ? form.querySelectorAll("button") : [element]).forEach(function (b) {
        b.disabled = true; b.setAttribute("aria-disabled", "true"); b.style.pointerEvents = "none";
      });
    }, 0);
  }
  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[data-wait]");
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey) wait(link, link.dataset.wait);
  });
  document.addEventListener("submit", function (event) {
    var button = event.submitter, text = (button && button.dataset.wait) || event.target.dataset.wait;
    if (text) wait(event.target, text);
  });
})();
</script>"""

SHELL = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · Sofibot</title><style>""" + STYLE + """</style></head>
<body><header><a class="brand" href="/explore">Sofibot</a><nav>{nav}</nav><div class="account">{account}</div></header>
<main>{body}</main>""" + WAIT_SCRIPT + """</body></html>"""
