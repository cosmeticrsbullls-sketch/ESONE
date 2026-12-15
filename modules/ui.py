"""Shared ESONE presentation; no business records are changed here."""
from html import escape
from hashlib import sha256
from pathlib import Path
from modules.button_icons import CSS as ACTION_ICON_CSS, decorate_controls, svg as action_svg
from modules.roles import FIELD_ROLES, role_label

LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "earthshine-logo.png"

def brand_mark():
    if LOGO_PATH.exists():
        return '<img class="earthshine-logo" src="/assets/earthshine-logo.png" alt="Earthshine Professional">'
    return '<div class="earthshine-wordmark">EARTHSHINE <span>PROFESSIONAL</span></div>'


CSS = r'''
:root{--ink:#202b35;--muted:#6c7783;--paper:#f5f6f8;--gold:#ae842d;--line:#e4e8ed;--nav:#17232d;--radius:16px}
*{box-sizing:border-box}body{font-family:Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,Arial,sans-serif!important;background:var(--paper)!important;color:var(--ink)!important;line-height:1.5!important;margin:0!important;font-size:15px!important}a{color:#8b641d!important;text-decoration:none!important}@media(hover:hover) and (pointer:fine){a:hover{text-decoration:underline!important}}h1,h2,h3{line-height:1.2;color:var(--ink);letter-spacing:-.025em}h1{font-size:30px!important;margin:6px 0 22px!important}h2{font-size:23px!important}p{color:var(--muted)}small{color:var(--muted)!important}label{color:#46515e!important;font-size:13px;font-weight:600}input,select,textarea{background:#fff!important;color:var(--ink)!important;border:1px solid #d6dde5!important;border-radius:9px!important;font:inherit!important;padding:11px 13px!important;min-height:44px;max-width:100%;margin:0!important}textarea{min-height:100px;resize:vertical}input:focus,select:focus,textarea:focus{outline:3px solid #e9d8aa!important;outline-offset:1px;border-color:var(--gold)!important}button,.primary{background:var(--gold)!important;color:#fff!important;border:1px solid var(--gold)!important;border-radius:9px!important;padding:12px 20px!important;font:600 14px ui-sans-serif,system-ui!important;cursor:pointer;min-height:44px;transition:background .15s}@media(hover:hover) and (pointer:fine){button:hover,.primary:hover{background:#926c20!important;text-decoration:none!important}}a:focus-visible,button:focus-visible{outline:3px solid #b99343;outline-offset:4px}table{border-collapse:collapse!important;width:100%!important;font-size:13px!important}th{background:#f4f6f8!important;color:#5b6774!important;font-size:11px!important;text-transform:uppercase;letter-spacing:.05em;font-weight:700}td,th{padding:15px 16px!important;border-bottom:1px solid var(--line)!important;text-align:left;vertical-align:top!important}@media(hover:hover) and (pointer:fine){tr:hover td{background:#fcfbf7}}table a{font-weight:600}.table,.table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:12px;margin-top:20px}.table table{min-width:760px}body.esone-app{padding:94px 28px 36px 256px!important;display:block!important;min-height:100vh}body.esone-app>header{display:none!important}body.esone-app>main,body.esone-app>.container,body.esone-app>.content{width:100%;max-width:1320px!important;margin:0 auto!important;padding:0!important;background:transparent!important;border-radius:0!important}main>.card,.panel,.card{background:white!important;border:1px solid var(--line)!important;border-radius:var(--radius)!important;padding:26px!important;color:var(--ink)!important;max-width:none!important;box-shadow:0 4px 18px #1c283505;margin-bottom:24px!important}body.esone-app>main:not(.dashboard){background:white!important;border:1px solid var(--line)!important;padding:28px!important;border-radius:var(--radius)!important}.gold{color:var(--gold)!important}.esone-sidebar{position:fixed;inset:0 auto 0 0;width:228px;background:var(--nav);padding:28px 18px;z-index:20;display:flex;flex-direction:column}.esone-brand{font-size:27px;font-weight:800;color:white!important;letter-spacing:-1px;margin:0 12px 8px}.esone-brand span{color:#d6b76b}.esone-caption{font-size:10px;letter-spacing:.17em;text-transform:uppercase;color:#8e9ea9;margin:0 12px 34px}.esone-sidebar .nav-label{font-size:10px;letter-spacing:.12em;color:#8494a2;margin:16px 14px 10px}.esone-links{display:flex;flex-direction:column;gap:5px}.esone-links a{color:#b8c4ce!important;display:flex;align-items:center;gap:12px;padding:12px 14px;border-radius:9px;font-size:13px;font-weight:500;white-space:nowrap}@media(hover:hover) and (pointer:fine){.esone-links a:hover{background:#23323f;text-decoration:none!important;color:white!important}}.esone-links a.active{background:#ae842d24;color:#ecd397!important;box-shadow:inset 3px 0 #c5a359}.nav-icon{width:20px;height:20px;display:inline-flex;align-items:center;justify-content:center}.nav-icon svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}.sidebar-foot{margin-top:auto;font-size:11px;color:#8e9ea9;padding:20px 12px 0}.esone-topbar{position:fixed;left:228px;right:0;top:0;height:68px;background:#fffffff5;border-bottom:1px solid var(--line);z-index:15;display:flex;align-items:center;justify-content:space-between;padding:0 28px;gap:18px}.esone-topbar .breadcrumb{font-size:13px;color:#77828e}.esone-topbar .breadcrumb strong{color:#26333f;font-weight:600}.account{display:flex;align-items:center;gap:12px;font-size:12px}.avatar{width:34px;height:34px;background:#f1e8d4;color:#876520;border-radius:50%;display:grid;place-items:center;font-weight:700}.account small{display:block;font-size:10px}.account .logout{margin-left:12px;color:#63707b!important}.hero{display:flex;align-items:flex-start;justify-content:space-between;gap:20px;margin-bottom:28px}.hero h1{font-size:32px!important;margin-bottom:8px!important}.hero p{margin:0}.eyebrow{color:var(--gold);font-size:11px;text-transform:uppercase;letter-spacing:.12em;font-weight:700;margin-bottom:10px}.actions{display:flex;gap:10px;flex-wrap:wrap}.primary,.secondary{display:inline-flex;align-items:center;gap:8px;font-size:13px;font-weight:600;text-decoration:none!important}.secondary{border:1px solid #d5dce3;border-radius:9px;background:white;padding:11px 17px;color:#3a4956!important}.metrics{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px;margin-bottom:32px}.metric{display:block;background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 22px;color:var(--ink)!important;text-decoration:none!important;transition:transform .15s,box-shadow .15s}@media(hover:hover) and (pointer:fine){.metric:hover{transform:translateY(-2px);box-shadow:0 8px 24px #17232d09}}.metric .metric-label{font-size:12px;color:#6b7885;font-weight:600}.metric .number{font-size:36px;font-weight:700;line-height:1.2;margin:12px 0;color:var(--ink)}.metric strong{font-weight:700}.metric .hint{font-size:11px;color:#8a95a0}.section-heading{display:flex;align-items:center;justify-content:space-between;margin:6px 0 18px}.section-heading h2{margin:0;font-size:20px!important}.module-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:18px}.module-card{display:flex;flex-direction:column;background:#fff;border:1px solid var(--line);border-radius:14px;padding:24px;min-height:200px;text-decoration:none!important;color:var(--ink)!important}@media(hover:hover) and (pointer:fine){.module-card:hover{border-color:#c7af75;box-shadow:0 6px 20px #17232d07}}.module-card .module-icon{color:#9b762b;background:#f8f3e8;border-radius:10px;padding:10px;width:40px;height:40px;margin-bottom:20px}.module-card h3{font-size:17px;margin:0 0 8px}.module-card p{font-size:12px;margin:0 0 18px}.module-card .open{font-size:12px;color:#9b762b;font-weight:600;margin-top:auto}.workflow>nav{display:none}.workflow form[method=post]{display:grid;grid-template-columns:1fr 1fr;gap:4px 22px;max-width:940px;margin-top:24px}.workflow form[method=post] label{display:grid;gap:7px;align-content:start;margin:8px 0}.workflow form[method=post] input,.workflow form[method=post] select,.workflow form[method=post] textarea{width:100%}.workflow form[method=post] button{grid-column:1/-1;width:max-content;margin-top:12px}.workflow form[method=post]>p{grid-column:1/-1;font-size:12px}.workflow form[method=post] label:has(textarea){grid-column:1/-1}main>form:not([method]){display:flex;align-items:end;gap:12px;flex-wrap:wrap;background:#f7f8fa;border:1px solid var(--line);padding:16px;border-radius:12px;margin:20px 0}main>form:not([method]) label{display:grid;gap:5px}main>form:not([method]) input{max-width:260px}.toolbar{flex-wrap:wrap}body.esone-login{min-height:100vh;display:flex!important;align-items:center;justify-content:center;padding:24px!important;background:radial-gradient(ellipse at 20% 0%,#f2e6cd,transparent 50%),#f7f8fa!important}.login-box{width:min(430px,100%)!important;background:white!important;border:1px solid var(--line)!important;border-radius:20px!important;padding:40px!important;box-shadow:0 20px 60px #20303e0a}.login-box h1{font-size:36px!important;text-align:center}.login-box .subtitle{font-size:13px;color:var(--muted)!important;margin:12px 0 28px}.login-box input{width:100%}.login-box label{margin:18px 0 8px}.login-box button{width:100%;margin-top:24px}.error{background:#fff0ee!important;color:#a33b31!important;border:1px solid #f1d0cb;padding:12px;border-radius:8px}.login-foot{text-align:center;font-size:11px;color:#8c959c;margin-top:24px}.esone-app .stats{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.esone-app .stat{background:white!important;border:1px solid var(--line)!important;color:var(--ink)!important}.esone-app .menu a{background:#fff!important;border:1px solid var(--line)!important;color:var(--ink)!important}.esone-app .ok{color:#267454!important}
@media(min-width:901px){.esone-app .table-wrap{max-width:100%}.esone-app .container .panel form .grid{gap:18px 22px}}
@media(max-width:1100px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.module-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.hero{flex-direction:column}}
@media(max-width:900px){body.esone-app{padding:0 16px 24px!important}.esone-sidebar{position:relative;width:auto;margin:0 -16px;padding:16px;display:block}.esone-brand{font-size:23px;margin:0 4px 12px}.esone-caption,.nav-label,.sidebar-foot{display:none}.esone-links{flex-direction:row;overflow-x:auto;gap:5px;padding-bottom:2px}.esone-links a{padding:9px 12px;font-size:12px}.esone-links a.active{box-shadow:inset 0 -2px #c5a359}.esone-topbar{position:sticky;left:auto;height:60px;margin:0 -16px 24px;padding:0 16px;top:0}.account small,.breadcrumb{display:none}.account .logout{margin-left:4px}.esone-app>main:not(.dashboard){padding:20px!important}.workflow form[method=post]{grid-template-columns:1fr}.workflow form[method=post] button{width:100%}.hero h1{font-size:27px!important}.grid{grid-template-columns:1fr!important}.full{grid-column:auto!important}}
@media(max-width:520px){.metrics{gap:10px}.metric{padding:16px}.metric .number{font-size:30px}.metric .metric-label{font-size:11px}.module-grid{grid-template-columns:1fr}.module-card{min-height:170px;padding:20px}.login-box{padding:28px!important}.account .account-name{max-width:165px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.esone-app .stats{grid-template-columns:1fr}.actions{width:100%}.actions a{flex:1;justify-content:center}main>form:not([method])>*{width:100%;max-width:none!important}main>form:not([method]) input{max-width:none!important}h1{font-size:25px!important}}

button,.primary,.secondary{min-height:52px!important;padding:14px 22px!important;font-size:15px!important}.esone-app input,.esone-app select{min-height:48px}.choice-group{grid-column:1/-1;border:0;padding:0;margin:12px 0 6px;min-width:0}.choice-group legend{font-size:13px;font-weight:600;color:#46515e;margin-bottom:10px}.choice-options{display:flex;flex-wrap:wrap;gap:10px}.workflow form[method=post] .choice-options label.choice{display:flex;align-items:center;gap:9px;border:1px solid #d9dfe6;border-radius:10px;padding:13px 17px;min-height:52px;background:#fff;cursor:pointer;margin:0;min-width:155px;font-size:14px}.workflow form[method=post] .choice input[type=radio]{width:19px;height:19px;min-height:19px;accent-color:#ae842d;flex:0 0 auto;margin:0!important;padding:0!important}.choice-options .choice:has(input:checked){background:#faf4e7!important;border-color:#b58b39!important;color:#805d1c!important;box-shadow:0 0 0 1px #b58b39}.choice-options .choice:focus-within{outline:3px solid #e9d8aa;outline-offset:2px}@media(hover:hover) and (pointer:fine){.choice-options .choice:hover{border-color:#b58b39}}@media(max-width:520px){.choice-options{display:grid;grid-template-columns:1fr 1fr}.workflow form[method=post] .choice-options label.choice{min-width:0;padding:12px;font-size:13px}.primary,.secondary{font-size:14px!important}}
.earthshine-logo{display:block;width:180px;max-height:120px;object-fit:contain;margin:0 auto 24px;background:white;border-radius:8px;padding:8px}.earthshine-wordmark{font-size:14px;letter-spacing:.13em;color:#d6b76b;text-align:center;font-weight:600;margin:0 0 24px}.earthshine-wordmark span{display:block;font-size:9px;letter-spacing:.25em;margin-top:4px}.login-box .earthshine-wordmark{color:#8b6a24;margin-bottom:28px}.login-box .earthshine-logo{padding:0}.workflow [hidden]{display:none!important}@media(max-width:900px){.esone-sidebar .earthshine-logo{position:absolute;right:16px;top:12px;width:100px;height:38px;margin:0;padding:3px}.esone-sidebar .earthshine-wordmark{position:absolute;right:20px;top:15px;margin:0;font-size:11px}.esone-sidebar .earthshine-wordmark span{font-size:7px}}
.esone-app .today{background:#fff!important;color:var(--ink)!important;border:1px solid var(--line)!important;border-radius:16px!important}.esone-app .welcome,.esone-app .label{color:#697582!important}.esone-app .checkin{font-size:23px!important}.esone-topbar .logout{margin:0 0 0 12px!important;display:inline!important;text-align:left!important}
#new-salon{scroll-margin-top:90px}.salon-picker{min-width:0}.salon-picker>label{display:grid;gap:8px}.salon-picker input,.salon-picker select{width:100%}.salon-picker>.secondary{margin:10px 0;font-size:13px!important;min-height:44px!important;padding:10px 15px!important}.salon-help{display:block;font-weight:400}.calendar-panel{border:1px solid var(--line);border-radius:14px;padding:20px;margin:24px 0}.calendar-header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:18px}.calendar-header h2{margin:0}.calendar-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px}.weekday{font-size:11px;font-weight:700;text-align:center;color:#74808c;padding:8px}.calendar-day{min-height:88px;border:1px solid #e4e8ed;border-radius:10px;padding:12px;color:var(--ink)!important;display:flex;flex-direction:column;gap:8px;text-decoration:none!important;background:#fff}.calendar-day.booked{background:#fbf1da;border-color:#d7b666}.calendar-day.selected{outline:3px solid #ae842d;outline-offset:1px}.calendar-day.today{box-shadow:inset 0 3px #438da9}@media(hover:hover) and (pointer:fine){.calendar-day:hover{border-color:#8b641d}}.calendar-day small{font-size:11px}.calendar-legend{font-size:12px}.calendar-day.empty{background:#f7f8fa;min-height:88px}.calendar-toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.calendar-toolbar select,.calendar-toolbar input{min-width:160px}@media(max-width:600px){.calendar-panel{padding:12px}.calendar-grid{gap:4px}.calendar-day{min-height:68px;padding:7px;font-size:13px}.calendar-day small{font-size:9px}.calendar-header h2{font-size:18px!important}.calendar-header a{font-size:12px}.calendar-legend{font-size:11px}}
'''

ICONS = {
 'dashboard':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
 'clients':'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M22 21v-2a4 4 0 0 0-3-3.87"/><circle cx="9" cy="7" r="4"/><path d="M16 3a4 4 0 0 1 0 8"/>',
 'visits':'<path d="M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
 'calls':'<path d="M22 16.9v3a2 2 0 0 1-2.2 2A20 20 0 0 1 2 4.2 2 2 0 0 1 4 2h3l2 5-2 2a16 16 0 0 0 8 8l2-2Z"/>',
 'demos':'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18M8 15h3M8 18h6"/>',
 'reports':'<path d="M4 3v18h17M8 16v-5M13 16V7M18 16v-8"/>',
}
def icon(key):
    mapped={'dashboard':'home','clients':'users','visits':'sales','calls':'call','demos':'demo','reports':'reports','collection':'collection','order':'order','attendance':'in'}
    return '<span class="nav-icon">'+action_svg(mapped.get(key,key))+'</span>'

def notification_bell():
    return '<a class="header-notifications" href="/notifications" aria-label="Notifications" title="Notifications">'+action_svg('bell')+'<span class="notification-count" hidden></span></a>'

NOTIFICATION_SCRIPT = r'''<script>(()=>{
const bell=document.querySelector('.header-notifications');if(!bell)return;
const badge=bell.querySelector('.notification-count');
async function updateNotifications(){
 try{
  const response=await fetch('/notifications/count',{cache:'no-store',headers:{Accept:'application/json'}});
  if(!response.ok||response.redirected)return;
  const data=await response.json();const count=data.unread;
  if(!Number.isInteger(count)||count<0)return;
  badge.hidden=count===0;badge.textContent=String(count);
  bell.classList.toggle('has-unread',count>0);
  bell.setAttribute('aria-label',count>0?'Notifications, '+count+' unread':'Notifications, no unread updates');
  bell.title=count>0?count+' unread notifications':'No unread notifications';
 }catch(error){}
}
updateNotifications();setInterval(()=>{if(!document.hidden)updateNotifications();},60000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)updateNotifications();});
})();</script>'''

CSS += '''
.home-quick-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:20px;width:100%;max-width:760px}
.esone-app .home-quick-actions a{display:flex;align-items:center;justify-content:center;text-align:center;min-height:68px!important;width:100%;height:100%;margin:0!important;box-sizing:border-box;line-height:1.4}
.esone-topbar .header-notifications{position:relative;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;min-width:44px;flex:0 0 44px;margin-right:12px;border:1px solid #dce2e8;border-radius:12px;color:#52616d!important;background:#fff;text-decoration:none}
.header-notifications svg{width:23px;height:23px}.header-notifications.has-unread{background:#fff5f3;border-color:#edb3aa;color:#b93829!important}
.header-notifications .notification-count{position:absolute;right:-6px;top:-7px;display:flex;align-items:center;justify-content:center;min-width:21px;height:21px;padding:0 5px;border-radius:20px;background:#c9362b;color:#fff;font-size:11px;font-weight:700;border:2px solid #fff;box-sizing:content-box}
.header-notifications .notification-count[hidden]{display:none!important}.header-notifications:focus-visible{outline:3px solid #b58b39;outline-offset:3px}
@media(max-width:600px){.home-quick-actions{gap:10px}.esone-app .home-quick-actions a{font-size:13px!important;padding:12px 8px!important;min-height:72px!important}.esone-topbar .account-name{display:none}.esone-topbar .header-notifications{margin-right:8px}}
'''

def navigation(path, name, role):
    management=role in {'SUPER_ADMIN','MANAGEMENT','OFFICE'}
    links=[('/workspace','Home','dashboard'),('/workspace/sales','Sales','visits'),('/workspace/collection','Collection','collection'),('/workspace/demo','Demo','demos'),('/orders','Book Order','order'),('/attendance','Attendance','attendance'),('/notifications','Notifications','bell')]
    if management:links += [('/command-center','Command Center','reports'),('/billing/invoices','Billing & Ledger','reports'),('/inventory','Inventory','order')]
    if role in {'SUPER_ADMIN','MANAGEMENT','OFFICE'} | FIELD_ROLES:links += [('/collections/receipts','Payment Receipts','collection'),('/returns','Returns & Credit','order')]
    links += [('/company-policy','Company Policy','reports'),('/account/password','Change Password','lock')]
    items=''.join(f'<a href="{url}" class="{"active" if path==url or (url not in {"/workspace","/command-center","/mobile","/calls/new"} and path.startswith(url+"/")) or (url=="/operations" and path.startswith("/ptps/")) else ""}">{icon(key)}{label}</a>' for url,label,key in links)
    current=next((label for url,label,key in sorted(links,key=lambda item:len(item[0]),reverse=True) if path==url or path.startswith(url+'/')),'Workspace')
    dropdown='<label class="mobile-menu">Menu<select aria-label="Main menu" onchange="if(this.value)location.href=this.value">'+''.join(f'<option value="{url}" {"selected" if label==current else ""}>{label}</option>' for url,label,key in links)+'</select></label>'
    initial=escape((name or 'E')[0].upper())
    return f'''<aside class="esone-sidebar" aria-label="Main navigation"><a class="esone-brand" href="/workspace">ES<span>ONE</span></a><div class="esone-caption">Business workspace</div>{brand_mark()}<div class="nav-label">WORKSPACE</div><nav class="esone-links">{items}</nav>{dropdown}<div class="sidebar-foot">Earthshine business operations<br>One connected workspace.</div></aside><div class="esone-topbar"><div class="breadcrumb">Workspace / <strong>{current}</strong></div><div class="account">{notification_bell()}<span class="avatar">{initial}</span><div class="account-name">{escape(name)}<small>{escape(role_label(role))}</small></div><a class="logout" href="/logout">Sign out</a></div></div>'''

def enhance(document, path, name='', role='', signed_in=False):
    if '</head>' not in document or '<body' not in document:return document
    document=document.replace('</head>',('<meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="/assets/esone.css?v=__CSS_VERSION__"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png"><link rel="icon" type="image/png" sizes="192x192" href="/assets/icon-192.png"><meta name="theme-color" content="#f5f6f8"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="ESONE"><meta name="apple-mobile-web-app-status-bar-style" content="default"></head>').replace('__CSS_VERSION__',sha256(CSS.encode()).hexdigest()[:16]),1)
    start=document.index('<body');end=document.index('>',start)
    is_login=path in {'/','/login','/login/'} and not signed_in
    cls='esone-login' if is_login else 'esone-app'
    document=document[:end]+f' class="{cls}"'+document[end:]
    if signed_in:document=document[:document.index('>',start)+1]+navigation(path,name,role)+document[document.index('>',start)+1:]
    if is_login:document=document.replace('<div class="login-box">','<div class="login-box">'+brand_mark(),1)
    if is_login:document=document.replace('</form>','</form><p><a href="/forgot-password">Forgot password?</a></p><div class="login-foot">Earthshine Professional · Business workspace</div>',1)
    if signed_in:
        document=document.replace('</body>', NOTIFICATION_SCRIPT+ACTION_FEEDBACK_SCRIPT+'<script src="/assets/business-picker.js?v=1" defer></script></body>')
        document=document.replace('</body>', '<script>document.querySelectorAll("table").forEach(t=>{const labels=Array.from(t.querySelectorAll("thead th, tr:first-child th")).map(x=>x.textContent.trim());t.querySelectorAll("tr").forEach(r=>r.querySelectorAll("td").forEach((d,i)=>d.dataset.label=labels[i]||""));});</script></body>')
    return decorate_controls(document)

CSS += """
.workspace-buttons{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}.workspace-buttons a{display:flex;align-items:center;justify-content:center;min-height:180px;font-size:32px;font-weight:700;border:1px solid #d7b666;border-radius:18px;background:#fff8e8}.esone-app img{max-width:100%;height:auto}.esone-app main{min-width:0}.esone-app textarea{width:100%;min-height:100px}.esone-app td{overflow-wrap:anywhere}
@media(max-width:600px){.workspace-buttons{grid-template-columns:1fr}.workspace-buttons a{min-height:120px;font-size:30px}.esone-app .table table,.esone-app table{min-width:0!important}.esone-app table,.esone-app tbody,.esone-app tr,.esone-app td{display:block;width:100%}.esone-app thead,.esone-app tr:has(th){display:none}.esone-app tr{border:1px solid #ddd;border-radius:12px;margin:12px 0;padding:12px}.esone-app td{border:0;padding:7px 0}.esone-app td:before{content:attr(data-label);font-weight:600;display:block;font-size:12px;color:#697582}.esone-app input,.esone-app select{max-width:100%!important}.calendar-grid{overflow:hidden}}
"""

CSS += """
body::before{content:'';position:fixed;inset:0;pointer-events:none;background-image:url('/assets/icon-192.png');background-repeat:repeat;background-size:130px 130px;opacity:.035;z-index:0}body>main,.login-box{position:relative;z-index:1}body.esone-app>main:not(.dashboard){background:#fffffff2!important}.mobile-menu{display:none}.full,.pdf-share{grid-column:1/-1}.workspace-buttons{grid-template-columns:repeat(4,minmax(0,1fr))}.workspace-buttons a{font-size:28px}.pdf-share{margin:18px 0}.pdf-share button{width:auto!important}.pdf-share p{font-size:12px}.workspace-buttons+.actions{margin-bottom:18px}.table input[type=number]{width:110px!important;min-width:85px}.table small{display:block}
@media(max-width:900px){.esone-sidebar .esone-links{display:none}.mobile-menu{display:grid;gap:6px;color:#fff!important;margin-top:18px}.mobile-menu select{width:100%;max-width:100%!important}.workspace-buttons{grid-template-columns:1fr 1fr}.workspace-buttons a{min-height:120px;font-size:25px}}
@media(max-width:420px){.workspace-buttons a{font-size:23px;min-height:100px}}
"""
CSS += """
.esone-app main{background-image:linear-gradient(#ffffffed,#ffffffed),url('/assets/icon-192.png')!important;background-size:auto,150px 150px!important;background-repeat:repeat!important}.esone-app main.dashboard{background-color:transparent!important}.pdf-share{background:#ffffffcc;border-radius:12px;padding:14px}.workflow details{grid-column:1/-1}.workflow .full{grid-column:1/-1!important}
"""

# Shared action feedback. Navigation and submission states clear on browser Back.
ACTION_FEEDBACK_SCRIPT = r'''<script>(()=>{
const pendingForms=new Map(), pendingLinks=new Set();
function reset(){
 pendingLinks.forEach(link=>{link.classList.remove('is-navigating');link.removeAttribute('aria-busy');});pendingLinks.clear();
 pendingForms.forEach((state,form)=>{form.removeAttribute('aria-busy');if(state.button){state.button.innerHTML=state.html;state.button.removeAttribute('aria-disabled');state.button.classList.remove('is-submitting');}});pendingForms.clear();
}
document.addEventListener('click',event=>{
 const link=event.target.closest('a[href]');
 if(!link||event.defaultPrevented||event.button!==0||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||link.hasAttribute('download')||(link.target&&link.target!=='_self'))return;
 const url=new URL(link.href,location.href);
 if(url.origin!==location.origin||url.pathname===location.pathname&&url.search===location.search)return;
 if(!link.matches('.primary,.secondary,.workspace-buttons a,.esone-links a,.header-notifications'))return;
 queueMicrotask(()=>{if(!event.defaultPrevented){link.classList.add('is-navigating');link.setAttribute('aria-busy','true');pendingLinks.add(link);}});
});
document.addEventListener('submit',event=>{
 const form=event.target;
 // A native attachment response does not navigate; leave download forms reusable.
 if(form.hasAttribute('data-download-form'))return;
 if(pendingForms.has(form)){event.preventDefault();return;}
 if(event.defaultPrevented)return;
 const button=event.submitter;
 // Run after form-specific validation/GPS handlers; keep submitter name/value intact.
 queueMicrotask(()=>{if(event.defaultPrevented)return;
 const state={button,html:button?button.innerHTML:''};pendingForms.set(form,state);form.setAttribute('aria-busy','true');
 if(button){if(button.tagName==='BUTTON')button.textContent='Processing…';button.setAttribute('aria-disabled','true');button.classList.add('is-submitting');}
 });
});
window.addEventListener('pageshow',reset);
})();</script>'''

CSS += """
.workspace-action-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-auto-rows:1fr;gap:16px;margin-top:20px}
.esone-app .workspace-action-grid a.secondary{display:flex;align-items:center;justify-content:center;width:100%;min-height:96px!important;height:100%;box-sizing:border-box;text-align:center;white-space:normal;line-height:1.4;margin:0!important;background:#fff8e8!important;color:#8e651c!important;border:1px solid #d7b666!important;border-radius:14px!important;font-weight:600}
.esone-app :is(button,input[type=submit],a.primary,a.secondary,.workspace-buttons a,.esone-links a,.header-notifications):not(#team-map *){transition:background-color .12s,border-color .12s,box-shadow .12s,transform .12s}
@media(hover:hover) and (pointer:fine){.esone-app :is(a.secondary,.workspace-buttons a):hover{background:#f6e9c8!important;border-color:#b58b39!important;color:#795415!important}}
.esone-app :is(button,input[type=submit],a.primary,a.secondary,.workspace-buttons a,.esone-links a,.header-notifications):not(:disabled):not(#team-map *):active,
.esone-app :is(.is-navigating,.is-submitting){background:#8e651c!important;color:#fff!important;border-color:#795415!important;box-shadow:inset 0 3px 6px #0003!important;transform:translateY(2px)}
.esone-app :is(button,input[type=submit],a.primary,a.secondary,.workspace-buttons a,.esone-links a,.header-notifications):not(#team-map *):focus-visible{outline:3px solid #b58b39!important;outline-offset:3px}
.esone-app :is(button[aria-pressed=true],a[aria-pressed=true]){background:#8e651c!important;color:#fff!important;border-color:#795415!important;box-shadow:inset 0 0 0 2px #f3d995!important}
.esone-app :is(button:disabled,input[type=submit]:disabled){opacity:.55;cursor:not-allowed}
.esone-app :is(.is-navigating,.is-submitting){cursor:wait;pointer-events:none}
.esone-app .is-navigating::after{content:' …';display:inline-block;margin-left:6px;font-weight:700}
@media(max-width:900px){.workspace-action-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:480px){.workspace-action-grid{grid-template-columns:1fr;gap:12px}.esone-app .workspace-action-grid a.secondary{min-height:76px!important}}
@media(prefers-reduced-motion:reduce){.esone-app :is(button,a,input){transition:none!important}}
"""

CSS += ACTION_ICON_CSS

CSS += """
[data-unified-business] select[hidden],.business-suggestions[hidden]{display:none!important}
[data-unified-business]{min-width:0}
[data-unified-business] input[type=search]{width:100%}
.business-suggestions{max-height:260px;overflow:auto;border:1px solid #c7a252;border-radius:9px;background:#fff;margin:4px 0 8px}
.esone-app .business-suggestions button{display:block;width:100%!important;grid-column:auto;text-align:left;background:#fff!important;color:#26343e!important;border:0!important;border-bottom:1px solid #eee!important;border-radius:0!important;padding:14px!important;margin:0!important}
.esone-app .business-suggestions button[aria-selected=true]{background:#fff2d4!important}
[data-unified-business]>small{display:block}
"""

CSS += '.esone-sidebar .esone-links{overflow-y:auto;min-height:0;flex:1}.finance-nav{display:flex;flex-wrap:wrap;gap:10px}.policy-item summary{min-height:44px}.workflow form[method=post] label.finance-check{display:flex;align-items:flex-start;gap:9px}.workflow label.finance-check input[type=checkbox]{width:20px!important;min-width:20px;min-height:20px;height:20px;flex:0 0 20px;margin-top:3px!important}'
CSS += '@media(max-width:700px){.finance-workspace form[method=post]{grid-template-columns:minmax(0,1fr)!important;gap:8px!important}.finance-workspace form,.finance-workspace input,.finance-workspace select,.finance-workspace textarea{min-width:0;max-width:100%}.finance-nav{line-height:2}}'
