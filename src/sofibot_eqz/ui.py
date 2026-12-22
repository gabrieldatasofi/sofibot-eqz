"""Shared look of the portal pages: header, navigation by role and the Datasofi style."""
from html import escape

from fastapi import Request
from fastapi.responses import HTMLResponse

from . import auth, visual
from .identity import ROLE_ADMIN, ROLE_AUTHOR, ROLE_QUERY, ROLE_REVIEWER, Identity, from_session


def user(request: Request) -> Identity | None:
    """The signed-in user (Entra ID or local account), or None when the portal has no per-user sign-in."""
    current = auth.current_user(request)
    return None if current is None else from_session(current)


def configuring() -> bool:
    """With per-person sign-in, until the data is connected (SQL Server, the schema contract and a data
    role with tables): only Administración makes sense, so the menu shows nothing else."""
    if not auth.per_user():
        return False
    from . import access
    from .admin import contract
    from .settings_check import sql_missing

    if sql_missing() or contract() is None:
        return True
    try:
        return not any(tables for tables in access.read().values())
    except access.PermissionsError:
        return True


def usable(who: Identity | None) -> set[str]:
    """The pages this person can do something in, for the menu: the others still explain, when opened
    by their address, which permission is missing. None: a portal without per-person sign-in."""
    from .pages import connection_settings  # pages imports this module

    settings = connection_settings()
    author, querier = (who is None or role in who.roles for role in (ROLE_AUTHOR, ROLE_QUERY))
    pages = {"explore", "informes"}
    if settings["consultas"] and who is not None and querier:
        pages.add("consultas")
    if (settings["informes"] and author) or (settings["consultas"] and querier):
        pages.add("conectar")
    if who is not None and ROLE_REVIEWER in who.roles:
        pages.add("revision")
    return pages


def page(request: Request, title: str, body: str, *, active: str = "", status: int = 200) -> HTMLResponse:
    who = user(request)
    setup = who is not None and configuring()
    shown = set() if setup else usable(who)
    links = [link for link in (("explore", "/explore", "Explorar"), ("informes", "/informes", "Informes"),
                               ("consultas", "/consultas", "Consultas"), ("conectar", "/conectar", "Conectar tu IA"),
                               ("revision", "/revision", "Revisión")) if link[0] in shown]
    if who is not None and ROLE_ADMIN in who.roles:
        links.append(("admin", "/admin", "Administración"))
    nav = "".join(f'<a href="{href}"{" aria-current=page" if key == active else ""}>{label}</a>'
                  for key, href, label in links)
    account = ""
    if who is not None:
        local = ' <span class="tag">cuenta local</span>' if who.via == "local" else ""
        account = (f'<a class="who" href="/perfil" title="Tu perfil y tus permisos">{escape(who.name or who.email)}{local}</a>'
                   '<a href="/auth/logout">Cerrar sesión</a>')
    if setup and ROLE_ADMIN not in who.roles:
        body = ('<p class="notice">Sofibot todavía se está configurando: en cuanto un administrador conecte los '
                'datos, aquí verás tus informes.</p>')
    elif who is not None and ROLE_ADMIN in who.roles and active != "admin":
        body = pending_notice() + body
    home = "/admin" if setup and ROLE_ADMIN in who.roles else "/explore"
    html = (SHELL.replace("{home}", home).replace("{title}", escape(title)).replace("{nav}", nav).replace("{account}", account)
            .replace("{body}", body + (visual.SCRIPT if 'class="viz"' in body else "")))
    return HTMLResponse(html, status)


def pending_notice() -> str:
    """For administrators: a line while something essential is still to configure (SQL Server, Entra ID)."""
    from .settings_check import pending

    required = [item["area"] for item in pending() if item["required"]]
    if not required:
        return ""
    return (f'<p class="notice">Falta por configurar: {escape(", ".join(required))}. '
            '<a href="/admin">Primeros pasos</a>.</p>')


def notice(text: str) -> str:
    return f'<p class="notice">{escape(text)}</p>'


def outcome(message: str = "", html: str = "", wrong=(), typed: dict[str, list[str]] | None = None) -> str:
    """What happened after sending a form, for just above its buttons (the page scrolls there).
    wrong: the fields to mark in red; typed: the posted fields, to put them back in the form."""
    if not message and not html:
        return ""
    if message:
        bad = message.startswith("No ") or " no es " in message
        html += (f'<p class="notice {"bad-notice" if bad else "ok-notice"}" role="{"alert" if bad else "status"}">'
                 f'{escape(message)}</p>')
    return f'<div id="resultado"{auth.result_data(wrong, typed)}>{html}</div>{auth.SHOW_RESULT}'


# --- Pieces shared by every page: an icon, one line and the long explanation folded -------

ICONS = {  # 24x24 line icons (drawn for Sofibot)
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><path d="M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.6c2.1.8 3.5 2.7 3.5 5.4"/>',
    "mobile": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="m9.5 12 2 2 3.5-4"/><path d="M11 18.5h2"/>',
    "copy": '<rect x="8.5" y="8.5" width="12" height="12" rx="2"/><path d="M15.5 8.5v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3"/>',
    "key": '<circle cx="8" cy="15" r="4.5"/><path d="m11.5 11.5 8-8"/><path d="m16 7 3 3"/>',
    "database": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/><path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 10h18M3 15h18M10 10v10"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2.5"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',
    "shield": '<path d="M12 2.5 4.5 5.5v6c0 4.6 3.1 8.2 7.5 10 4.4-1.8 7.5-5.4 7.5-10v-6z"/><path d="m9 12 2.2 2.2L15.5 10"/>',
    "report": '<rect x="4" y="2.5" width="16" height="19" rx="2.5"/><path d="M8 17v-4M12 17V8M16 17v-6"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 5 5"/>',
    "spark": '<path d="M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z"/><path d="M19 16.5v4M17 18.5h4"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8 12.3 2.7 2.7L16 9.5"/>',
    "eye": '<path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="2.8"/>',
    "book": '<path d="M4 4.5A2.5 2.5 0 0 1 6.5 2H20v17H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M4 21.5A2.5 2.5 0 0 0 6.5 22H20v-3"/>',
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
    "gear": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.2"/><circle cx="9" cy="17" r="2.2"/>',
    "terminal": '<rect x="2.5" y="4" width="19" height="16" rx="2.5"/><path d="m7 9 3 3-3 3M12.5 15H17"/>',
    "desktop": '<rect x="2.5" y="3.5" width="19" height="13" rx="2.5"/><path d="M8.5 21h7M12 16.5V21"/>',
    "code": '<path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16"/>',
    "chat": '<path d="M21 11.5c0 4.1-4 7.5-9 7.5-1.2 0-2.4-.2-3.5-.6L3.5 20l1.4-3.9C3.7 14.8 3 13.2 3 11.5 3 7.4 7 4 12 4s9 3.4 9 7.5z"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.1"/>',
}
MICROSOFT = ('<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path fill="#f25022" d="M2 2h9.5v9.5H2z"/>'
             '<path fill="#7fba00" d="M12.5 2H22v9.5h-9.5z"/><path fill="#00a4ef" d="M2 12.5h9.5V22H2z"/>'
             '<path fill="#ffb900" d="M12.5 12.5H22V22h-9.5z"/></svg>')


def svg(name: str, size: int = 24) -> str:
    if name == "microsoft":
        return MICROSOFT
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def icon(name: str) -> str:
    return f'<span class="icon">{svg(name)}</span>'


def head(title: str, lead: str, name: str, figures: str = "") -> str:
    """The top of a page: title, one line and its animated figure (visual.py) or, without one, an icon.
    lead is HTML."""
    if figures:
        return f'<div class="pagehead band"><div><h1>{escape(title)}</h1><p>{lead}</p></div>{visual.canvas(figures)}</div>'
    return f'<div class="pagehead">{icon(name)}<div><h1>{escape(title)}</h1><p>{lead}</p></div></div>'


def fold(summary: str, body: str, *, name: str = "info", id: str = "", open: bool = False) -> str:
    """A long explanation, one click away. summary is text; body is HTML."""
    return (f'<details class="fold"{f" id={chr(34)}{id}{chr(34)}" if id else ""}{" open" if open else ""}>'
            f'<summary>{svg(name, 18)}<span>{escape(summary)}</span></summary><div>{body}</div></details>')


def flow(*steps: tuple[str, str, str]) -> str:
    """What happens, in order: (icon, title, one line) side by side."""
    return '<ol class="flow">' + "".join(
        f"<li>{icon(name)}<b>{escape(title)}</b><span>{escape(text)}</span></li>" for name, title, text in steps) + "</ol>"


def empty(name: str, title: str, text: str, action: str = "") -> str:
    """Nothing to show yet, and what to do about it. text and action are HTML."""
    return (f'<div class="empty">{icon(name)}<b>{escape(title)}</b><p>{text}</p>'
            f'{f"""<div class="actions">{action}</div>""" if action else ""}</div>')


STYLE = visual.PALETTE + auth.WRONG_CSS + """
body{margin:0;min-height:100vh;color:var(--text);font:15px/1.6 Roboto,"Segoe UI",Arial,sans-serif;background:var(--bg)}
a{color:var(--link)}
header{position:sticky;top:0;z-index:5;background:var(--title);padding:0 clamp(16px,3vw,48px);display:flex;flex-wrap:wrap;gap:0 20px;align-items:center;min-height:60px}
header .brand{display:flex;align-items:center;gap:10px;font-size:18px;font-weight:700;margin-right:12px;color:#fff;text-decoration:none}
header .brand::before{content:"";width:22px;height:22px;background:""" + visual.BRAND + """ center/contain no-repeat}
header nav{display:flex;flex-wrap:wrap;gap:4px;flex:1;align-self:stretch}
header nav a{display:flex;align-items:center;min-height:44px;color:#c3cbe0;text-decoration:none;padding:2px 12px 0;font-size:14px;font-weight:500;border-bottom:2px solid transparent}
header nav a:hover,header .account a:hover{color:#fff}header nav a[aria-current]{color:#fff;border-bottom-color:#f0a261}
header .account{display:flex;gap:16px;align-items:center;font-size:14px;padding:8px 0}header .account a{color:#c3cbe0}header .account a.who{color:#fff}header .tag{background:rgba(255,255,255,.14);color:#fff}
main{padding:32px clamp(16px,3vw,48px) 64px}main p,main ul{max-width:90ch}main .notice{max-width:none}form.reject{display:flex;gap:8px;flex:1;min-width:260px;max-width:560px}
.split{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(300px,1fr);gap:0 36px;align-items:start}.split .cards{grid-template-columns:1fr}.split.even{grid-template-columns:1fr 1fr}@media (max-width:980px){.split{display:block}}
h1{font-size:28px;line-height:1.25;font-weight:700;letter-spacing:-.01em;margin:4px 0 10px;color:var(--title)}
h2{font-size:19px;font-weight:600;margin:32px 0 10px;color:var(--title)}h3{font-size:16px;font-weight:600;margin:18px 0 6px;color:var(--title)}
h4{font-size:14px;margin:14px 0 4px}p{margin:6px 0 10px}.meta{color:var(--soft);font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:16px}
.card,.panel{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:22px;box-shadow:var(--shadow)}
.card{display:flex;flex-direction:column}.card.big{padding:28px}.card h2,.card h3{margin-top:0}.card.off{background:var(--surface2)}
.card .icon{margin-bottom:14px}.card .actions{margin-top:auto;padding-top:16px}
.panel{margin:16px 0}.panel h2,.panel h3{margin-top:0}
.hello{text-align:center;margin:12px 0 30px}.hello h1{font-size:clamp(30px,3.6vw,46px);letter-spacing:-.025em;margin:0}.hello p{font-size:18px;color:var(--soft);margin:4px auto}
.features{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px}
.feature{display:flex;flex-direction:column;min-height:340px;padding:0 28px 28px;border-radius:12px;overflow:hidden;color:#fff;background:var(--blue)}.feature:nth-child(2){background:#176a9c}.feature:nth-child(3){background:#2c716f}
.feature>svg{display:block;width:100%;max-width:440px;margin:30px auto 26px}.feature h2{font-size:26px;line-height:1.2;color:#fff;margin:auto 0 6px}.feature p{color:#eef2fa;font-size:16px;margin:0}.feature .meta{color:#eef2fa;font-size:14px}
.feature a.button,.feature a.button.primary{background:#fff;border-color:#fff;color:var(--title)}.feature a.button:hover,.feature a.button.primary:hover{background:#e6ecf5}.feature.off{background:#66718a}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px;align-items:center}
a.button,button{font:inherit;font-size:14px;font-weight:500;padding:8px 16px;border:1px solid var(--line2);border-radius:6px;background:#fff;color:var(--title);cursor:pointer;text-decoration:none;display:inline-block;transition:border-color .15s,background .15s}
a.button:hover,button:hover{border-color:var(--blue);background:var(--surface2)}
a.button.primary,button.primary{background:var(--blue);border-color:var(--blue);color:#fff}
a.button.primary:hover,button.primary:hover{background:#1f2a52;border-color:#1f2a52}
button:disabled{opacity:.55;cursor:default}
table{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--line);font-size:14px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}th{background:var(--surface2);color:var(--soft);font-weight:500}
tr:hover>td{background:#fafbfd}td.num{text-align:right;font-variant-numeric:tabular-nums}.scroll{overflow-x:auto}
pre{background:var(--surface2);border:1px solid var(--line);border-radius:6px;padding:14px;overflow:auto;font-size:13px;max-height:520px}
code{background:#e9edf4;border-radius:4px;padding:1px 6px;font-size:90%}pre code{background:none;padding:0}
.notice{background:#fff;border:1px solid var(--line);border-left:3px solid var(--orange);border-radius:6px;padding:10px 14px}
.notice.ok-notice{border-left-color:var(--good)}.notice.bad-notice{border-left-color:var(--danger)}
.ok{color:var(--good);font-weight:500}.bad{color:var(--danger);font-weight:500}.warn{color:var(--warm);font-weight:500}
.tag{display:inline-block;font-size:12px;font-weight:500;line-height:1.6;padding:1px 8px;border-radius:4px;background:#e9edf4;color:var(--soft);margin-left:6px;white-space:nowrap}
td .tag:first-child{margin-left:0}.tag.mine{background:var(--tint);color:var(--link)}.tag.good{background:#e4f3ee;color:var(--good)}.tag.total{background:#fbeee3;color:var(--warm)}
form.inline{display:inline;margin:0}.stack label{display:block;margin:10px 0}.stack{max-width:none}.stack select{max-width:380px}.stack input:not([type=radio]):not([type=checkbox]){display:block;max-width:380px;width:100%;margin-top:4px}
.checks{display:flex;flex-wrap:wrap;gap:4px 16px;margin:4px 0 4px 24px}.checks .check{margin:0}
.qr{display:inline-block;background:#fff;padding:12px;border:1px solid var(--line);border-radius:8px}code.once{font-size:17px;padding:4px 10px}
form.grid,div.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:12px}
fieldset{border:1px solid var(--line);border-radius:6px;padding:8px 12px;margin:0}legend{font-size:13px;color:var(--soft)}
label{display:block;font-size:14px;color:var(--text)}
select,input[type=text],input[type=month],input[type=number],input[type=password],input[type=email],input[type=search],input:not([type]),textarea{font:inherit;width:100%;padding:8px 12px;border:1px solid var(--line2);border-radius:6px;background:#fff;color:var(--text)}
input::placeholder,textarea::placeholder{color:#6b7790}
.fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:4px 22px}.fields label{margin:8px 0}.stack .fields input:not([type=radio]):not([type=checkbox]),.stack .fields select{max-width:none;margin-top:4px}
.fields label .meta{display:block;margin-top:4px}input[type=checkbox],input[type=radio]{accent-color:var(--blue);width:16px;height:16px;vertical-align:-3px}
.doc{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:10px 32px 28px}.doc table{font-size:13px}
.doc h1{font-size:26px;margin-top:20px}.doc h2{border-bottom:1px solid var(--line);padding-bottom:6px}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible,summary:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
.waiting{display:flex;align-items:center;gap:10px;margin:12px 0;padding:10px 14px;background:#fff;border:1px solid var(--line);border-left:3px solid var(--cyan);border-radius:6px;font-weight:500}
.spinner{flex:none;width:20px;height:20px;border:3px solid var(--line);border-top-color:var(--cyan);border-radius:50%;animation:spin .8s linear infinite}
/* Each group: its name as a small heading over its tabs, and a line between groups. */
.tabs{display:flex;flex-wrap:wrap;align-items:stretch;margin:-12px 0 28px;border-bottom:1px solid var(--line)}
.tabgroup{display:flex;flex-direction:column;justify-content:flex-end;padding:0 14px}.tabgroup:first-child{padding-left:0}.tabgroup+.tabgroup{border-left:1px solid var(--line2)}
.tabgroup>div{display:flex;flex-wrap:wrap}.tabgroup span{padding:2px 10px 0;font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--link);cursor:default}
.tabs a{color:var(--soft);text-decoration:none;padding:10px;font-size:14px;border-bottom:2px solid transparent;margin-bottom:-1px}.tabs a:hover{color:var(--title)}
.tabs a[aria-current]{color:var(--title);font-weight:500;border-bottom-color:var(--blue)}
.progress{height:6px;background:var(--line);border-radius:3px;overflow:hidden;margin:12px 0}.progress span{display:block;height:100%;background:var(--teal)}
ol.steps{list-style:none;padding:0;margin:16px 0;background:#fff;border:1px solid var(--line);border-radius:8px;box-shadow:var(--shadow);overflow:hidden}.steps li{list-style:none;margin:0}.steps li+li{border-top:1px solid var(--line)}
details{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:12px 0}summary{cursor:pointer;font-weight:500;color:var(--title)}
details.step{border:0;border-radius:0;padding:0;margin:0}details.step>summary{display:flex;align-items:center;gap:14px;padding:12px 18px;list-style:none}details.step>summary>svg{flex:none;color:var(--soft)}
details.step>summary::-webkit-details-marker,details.fold>summary::-webkit-details-marker{display:none}details.step>summary:hover,details.fold>summary:hover{background:var(--surface2)}
details.step>summary::after,details.fold>summary::after{content:"+";margin-left:auto;font-size:20px;line-height:1;font-weight:400;color:var(--soft)}details.step[open]>summary::after,details.fold[open]>summary::after{content:"–"}
details.step>div{padding:0 18px 18px 94px}.step p{margin:0 0 4px}.step .title{display:flex;align-items:center;flex-wrap:wrap;gap:4px;color:var(--title)}.step.done .title{color:var(--soft)}
.step.current{box-shadow:inset 3px 0 0 var(--orange)}
.dot{flex:none;width:28px;height:28px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:600;background:#e9edf4;color:var(--soft)}
.step.done .dot{background:#e4f3ee;color:var(--good)}.step.current .dot{background:var(--blue);color:#fff}
.num,ol.guide>li::before{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:50%;background:var(--tint);color:var(--link);font-size:14px;font-weight:600}.num{margin-right:10px}
[id]{scroll-margin-top:84px}
.icon{flex:none;display:inline-flex;align-items:center;justify-content:center;width:42px;height:42px;border-radius:8px;color:var(--link);background:var(--tint)}
.pagehead{display:flex;gap:16px;align-items:center;margin:0 0 22px}.pagehead .icon{width:50px;height:50px}.pagehead h1{margin:0}.pagehead p{margin:2px 0 0;color:var(--soft)}
.docs{list-style:none;padding:0;max-width:none!important;display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}.docs a{display:flex;gap:12px;align-items:center;height:100%;padding:12px 16px;background:#fff;border:1px solid var(--line);border-radius:8px;color:var(--title);text-decoration:none}.docs a:hover{border-color:var(--cyan)}.docs svg{flex:none;color:var(--link)}
.pagehead.band{justify-content:space-between;min-height:184px;padding:12px 12px 12px 32px;border-radius:10px;background:#e9f0f8}.band h1{font-size:34px;letter-spacing:-.02em}.band p{font-size:16px;max-width:56ch}.band canvas{flex:none;width:min(44%,480px);height:170px}
@media (max-width:760px){.pagehead.band{flex-direction:column;align-items:stretch;padding:20px 18px 8px}.band canvas{width:100%;height:150px}.band h1{font-size:27px}}
details.fold{padding:0}details.fold>summary{display:flex;align-items:center;gap:10px;padding:12px 16px;list-style:none;border-radius:8px}details.fold>summary>svg{flex:none;color:var(--link)}details.fold>div{padding:4px 18px 14px}details.fold li{margin:6px 0}
ol.flow{list-style:none;padding:0;margin:16px 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:16px 28px}
.flow li{display:flex;flex-direction:column;gap:4px;padding:16px 0 0;border-top:2px solid var(--line2)}.flow b{color:var(--title);margin-top:8px}.flow span:not(.icon){color:var(--soft);font-size:14px}
.empty{display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px;padding:40px 24px;margin:16px 0;background:#fff;border:1px dashed var(--line2);border-radius:8px}.empty b{color:var(--title);font-size:17px;margin-top:8px}.empty p{margin:0;color:var(--soft);max-width:56ch}
.ask{display:flex;gap:14px;align-items:center;padding:14px 18px;margin:12px 0;border-radius:8px;background:var(--tint);color:var(--title)}.ask svg{flex:none;color:var(--link)}
ol.guide{list-style:none;counter-reset:g;padding:0;margin:8px 0}ol.guide>li{counter-increment:g;position:relative;padding:2px 0 14px 44px;margin:0}ol.guide>li::before{content:counter(g);position:absolute;left:0;top:0}
.facts{list-style:none;padding:0;margin:0}.facts li{display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--line)}.facts li:last-child{border:0}
.roles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px 24px;margin:16px 0}.roles div{display:flex;gap:12px;align-items:center}.roles p{margin:0}.roles b{color:var(--title);display:block}.roles .meta{display:block;line-height:1.35}
.grants th b{display:block;color:var(--title);font-weight:600}.grants th .meta{font-weight:400;line-height:1.35}.grants .first{border-left:1px solid var(--line2)}.grants .group{color:var(--link);font-weight:600}
.grants .lacks{color:var(--warm)}.grant{margin:6px 0 14px 24px}.grant .checks{margin:4px 0 0}
.perms{list-style:none;padding:0;margin:8px 0 0}.perms li{display:flex;gap:14px;align-items:center;padding:12px 0;margin:0;border-bottom:1px solid var(--line)}.perms li:last-child{border:0}.perms p{flex:1;margin:0}.perms b{display:block;color:var(--title)}.perms .off{filter:grayscale(1);opacity:.65}.perms .tag{flex:none}
.tables{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.tables .tag{margin:0}
code{overflow-wrap:anywhere}
@media (max-width:760px){header{position:static;justify-content:space-between}header nav{order:3;flex:0 0 100%;min-width:0;flex-wrap:nowrap;overflow-x:auto}header nav a{white-space:nowrap}.who{max-width:40vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tabs{flex-wrap:nowrap;overflow-x:auto}.tabgroup{flex:none;padding:0 8px}.tabgroup>div{flex-wrap:nowrap}.tabs a{white-space:nowrap;margin:0}}
@media (max-width:640px){main{padding-top:24px}h1{font-size:24px}.pagehead{align-items:flex-start}details.step>div{padding-left:18px}}
.wizard{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:24px clamp(16px,3vw,32px);margin:8px 0 28px;box-shadow:var(--shadow)}.wizard>h2{margin-top:0}
.wizard .question{border:0;border-top:1px solid var(--line);margin:0;padding:20px 0 8px;min-width:0}.wizard .path>.question:first-child{border-top:0;padding-top:4px}
.wizard legend{float:left;width:100%;padding:0;margin:0 0 6px;font-size:19px;font-weight:600;color:var(--title)}.wizard legend+*{clear:both}.wizard legend:focus,.wizard h3:focus{outline:none}
.answers{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin:12px 0 8px;clear:both}
button.answer{display:flex;gap:14px;align-items:center;text-align:left;padding:14px 16px;border:1.5px solid var(--line2);border-radius:8px;background:#fff;font-size:15px;line-height:1.35;width:100%}
button.answer b{display:block;color:var(--title);font-weight:600}button.answer small{display:block;margin-top:2px;color:var(--soft);font-size:13px}
button.answer .letter{flex:none;display:grid;place-items:center;width:32px;height:32px;border-radius:50%;border:1.5px solid var(--line2);font-weight:600;color:var(--soft)}
button.answer:hover{border-color:var(--cyan);background:#f7fafd}button.answer:focus-visible{outline:3px solid var(--cyan);outline-offset:2px}
button.answer[aria-pressed=true]{border-color:var(--blue);background:var(--tint)}button.answer[aria-pressed=true] .letter{background:var(--blue);border-color:var(--blue);color:#fff}
.wizard .result h3{display:flex;gap:10px;align-items:center;margin:0 0 10px;font-size:19px;color:var(--title)}.wizard .result h3 svg{color:var(--good);flex:none}
.wizard .result{background:var(--tint);border:1px solid var(--line);border-radius:8px;padding:18px 20px;margin-top:16px}.wizard .path>.result{border-top:1px solid var(--line)}
button.link{border:0;background:none;padding:0;color:var(--link);text-decoration:underline;font-size:inherit;font-weight:inherit}button.link:hover{background:none;color:var(--title)}
.wizard .restart{margin:14px 0 0}
.style-form textarea{width:100%;min-height:420px;font:14px/1.55 Consolas,"Cascadia Mono",monospace;padding:12px 14px;border:1px solid var(--line2);border-radius:8px;resize:vertical}
.tuneup-head{margin:12px 0 4px;font-family:ui-monospace,Consolas,monospace;color:var(--muted)}
.requests{list-style:none;padding:0;margin:8px 0}.requests li{border-top:1px solid var(--line);padding:10px 0}
.requests li p{margin:2px 0}.levels li{margin:4px 0}
.tabs .count{display:inline-block;min-width:18px;padding:0 5px;border-radius:9px;background:var(--warm);color:#fff;font-size:12px;text-align:center}
#mis-notas{min-height:160px}
.brand-form fieldset{border:0;padding:0;margin:14px 0 0}.brand-form legend{font-weight:500;margin-bottom:6px}
.brand-form fieldset label{display:flex;align-items:center;gap:8px;margin:4px 0;font-weight:400}
.brand-form .colour input{width:44px;height:32px;padding:2px;border:1px solid var(--line2);border-radius:6px;background:#fff;flex:none}
.brand-sample{border:1px solid var(--line);border-radius:12px;overflow:hidden;background:#f4f7fb}
.sample-bar{display:flex;align-items:center;gap:12px;padding:10px 14px;background:var(--bar,var(--c1));color:#fff;font-size:14px}
.sample-logo{display:flex;min-width:40px;min-height:30px;align-items:center}.sample-logo img{height:30px;max-width:140px;object-fit:contain;background:#fff;border-radius:6px;padding:3px 8px}
.sample-head{margin:14px;padding:18px;border-radius:12px;color:#fff;background:var(--head,linear-gradient(120deg,var(--c1),var(--c2) 160%));display:grid;gap:6px}
.sample-head span{font-size:12px;opacity:.85}
.sample-bars{display:flex;align-items:flex-end;gap:14px;height:110px;margin:0 14px 14px;padding:12px;background:var(--card,#fff);border-radius:12px}.sample-bars i{flex:1;border-radius:4px 4px 0 0}
.template-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:18px;margin:18px 0}
.template-card{display:flex;flex-direction:column;background:var(--surface);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.template-card .sample-bars{height:70px}.template-card .sample-head{padding:12px 14px}
.template-card.in-use{border:2px solid var(--good)}.template-card .brand-sample{border:0;border-radius:0}
.template-body{padding:12px 16px 16px}.template-body h3{margin:0 0 4px;font-size:17px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.template-body .actions{flex-wrap:wrap;gap:8px}.template-body form{display:inline}
.inline-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;align-items:end}
.merge-row{border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:10px 0}.merge-row legend{font-weight:500;padding:0 6px}
.answers-inline{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center}.answers-inline label{display:flex;align-items:center;gap:6px;font-weight:400}
.merge-texts{display:grid;grid-template-columns:1fr 1fr;gap:16px}.merge-texts>div{background:var(--surface2);border-radius:8px;padding:6px 12px;font-size:14px}
.swatch{display:inline-block;width:16px;height:16px;border-radius:4px;margin-right:3px;vertical-align:middle}
.logo-mini{height:24px;max-width:110px;object-fit:contain;vertical-align:middle;background:#fff;border:1px solid var(--line);border-radius:4px;padding:2px 6px}
ul.history{list-style:none;padding:0;margin:0}ul.history li{display:flex;justify-content:space-between;gap:16px;align-items:flex-start;padding:10px 0;border-top:1px solid var(--line)}
button.link.danger{color:#b42318}
@media(max-width:700px){.merge-texts{grid-template-columns:1fr}}
.import-guide{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 10px}.import-guide .button{cursor:pointer}
.preview-note{background:var(--surface2);border:1px solid var(--line);border-radius:10px;padding:4px 16px;margin:10px 0 16px;font-size:14px}
.style-preview{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:4px 20px 12px;max-height:560px;overflow:auto}
form.network label{display:flex;gap:10px;align-items:flex-start;margin:8px 0;line-height:1.4}form.network input{margin-top:3px;flex:none}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
@keyframes spin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.spinner{animation-duration:2.5s}*{transition:none!important}}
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
  function reveal() {  // a link to something inside a folded section opens it
    var target = location.hash && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (!target) return;
    for (var e = target; e; e = e.parentElement) if (e.tagName === "DETAILS") e.open = true;
    target.scrollIntoView();
  }
  window.addEventListener("hashchange", reveal);
  document.addEventListener("click", function (event) {
    if (event.target.closest('a[href^="#"]')) setTimeout(reveal, 0);
  });
  reveal();
  document.addEventListener("submit", function (event) {
    var button = event.submitter, text = (button && button.dataset.wait) || event.target.dataset.wait;
    if (text) wait(event.target, text);
  });
})();
</script>"""

SHELL = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · Sofibot</title><style>""" + STYLE + """</style></head>
<body><header><a class="brand" href="{home}">Sofibot</a><nav>{nav}</nav><div class="account">{account}</div></header>
<main>{body}</main>""" + WAIT_SCRIPT + """</body></html>"""
