"""Tshepo demo wallet + verifier, served from a Lambda function URL.

GET  /                         landing page (what Tshepo is and how to try it)
GET  /wallet                   wallet page (calls with PIN, or enter the code read out on the call)
GET  /verify                   verifier page (paste a token, or open /verify#<token>)
GET  /.well-known/did.json     did:web document for the issuer
GET  /.well-known/jwks.json    issuer public key (JWKS)
GET  /api/credential?code=1234 credential summary for an active 4-digit code (lockout after 5 misses)
GET  /api/credential?ref=X     credential summary by its unguessable ref
POST /api/present              {"ref", "disclose": [claim names]} -> {"token", "link"}
GET  /v/<id>                   verifier page for a stored presentation (short link for QR)
GET  /api/presentation/<id>    -> {"token"}
POST /api/verify               {"token"} -> verification result
POST /api/holder/login         {"pin"} -> {"session"}   (PIN-gated call history)
GET  /api/calls                Authorization: Bearer <session> -> recent calls
GET  /api/calls/<id>           Authorization: Bearer <session> -> transcript + credentials
"""

import base64
import json
import os
import time

import calls
import common
import landing
import sdjwt


def _resp(status, body, content_type="application/json"):
    if not isinstance(body, str):
        body = json.dumps(body)
    return {"statusCode": status, "headers": {"Content-Type": content_type,
                                              "Cache-Control": "no-store"}, "body": body}


def _body(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return {}


def _call_ref(item):
    call_id = item.get("call_id")
    if not call_id:
        return None
    call = calls.get_call(call_id)
    return {"id": call_id, "started_at": call["started_at"] if call else None,
            "caller": call["caller"] if call else None, "channel": call["channel"] if call else None}


def _summary(item):
    return {
        "ref": item["ref"],
        "call": _call_ref(item),
        "title": item.get("title"),
        "purpose": item.get("purpose"),
        "issuer": common.issuer_did(),
        "issued_at": int(item["issued_at"]),
        "valid_until": int(item["valid_until"]),
        "claims": json.loads(item["claims"]),
        "demo": True,
    }


def verify_token(token):
    result = sdjwt.verify(token, common.verify_digest, int(time.time()))
    p = result["payload"]
    return {
        "valid": result["valid"] and p.get("iss") == common.issuer_did(),
        "reason": result["reason"] if p.get("iss") in (None, common.issuer_did()) else "unknown issuer",
        "issuer": p.get("iss"),
        "subject": p.get("sub"),
        "demo": p.get("demo", False),
        "data_source": p.get("data_source"),
        "issued_via": next((e.get("channel") for e in p.get("evidence", [])
                            if e.get("type") == "VoiceCallIssuance"), None),
        "expires_at": p.get("exp"),
        "disclosed_claims": list(result["claims"].values()),
        "verified_at": int(time.time()),
    }


def lambda_handler(event, context):
    if not os.environ.get("WALLET_HOST"):
        # Function URL host isn't known at deploy time without a circular dependency.
        common.WALLET_HOST = event.get("requestContext", {}).get("domainName") or common.WALLET_HOST
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    qs = event.get("queryStringParameters") or {}

    if path == "/.well-known/jwks.json":
        return _resp(200, {"keys": [common.public_jwk()]})
    if path == "/.well-known/did.json":
        did = common.issuer_did()
        return _resp(200, {
            "@context": ["https://www.w3.org/ns/did/v1", "https://w3id.org/security/suites/jws-2020/v1"],
            "id": did,
            "verificationMethod": [{"id": common.kid(), "type": "JsonWebKey2020", "controller": did,
                                    "publicKeyJwk": common.public_jwk()}],
            "assertionMethod": [common.kid()],
        })
    if path == "/api/credential" and method == "GET":
        if qs.get("ref"):
            item = common.load_by_ref(qs["ref"])
            if not item:
                return _resp(404, {"error": "This credential has expired or doesn't exist."})
            return _resp(200, _summary(item))
        ip = event.get("requestContext", {}).get("http", {}).get("sourceIp")
        if common.locked_out(ip):
            return _resp(429, {"error": "Too many wrong codes. Try again in 15 minutes, or sign in "
                                        "under My calls to see your credentials."})
        item = common.load_credential(qs.get("code"))
        if not item:
            common.record_miss(ip)
            return _resp(404, {"error": "That code doesn't match an active credential. Codes are "
                                        "4 digits and work for 24 hours."})
        return _resp(200, _summary(item))
    if path == "/api/present" and method == "POST":
        body = _body(event)
        item = common.load_by_ref(body.get("ref"))
        if not item:
            return _resp(404, {"error": "This credential has expired or doesn't exist."})
        names = body.get("disclose") or [c["name"] for c in json.loads(item["claims"])]
        token = sdjwt.present(item["sd_jwt"], names)
        link = f"https://{common.WALLET_HOST}/v/{common.save_presentation(token)}"
        return _resp(200, {"token": token, "link": link})
    if path.startswith("/api/presentation/") and method == "GET":
        token = common.load_presentation(path.rsplit("/", 1)[-1])
        if not token:
            return _resp(404, {"error": "This link has expired or doesn't exist."})
        return _resp(200, {"token": token})
    if path == "/api/verify" and method == "POST":
        token = _body(event).get("token", "")
        if not token:
            return _resp(400, {"error": "token is required"})
        return _resp(200, verify_token(token))
    if path == "/api/holder/login" and method == "POST":
        if not common.holder_secret():
            return _resp(503, {"error": "Call history isn't configured on this wallet."})
        if not common.check_pin(_body(event).get("pin")):
            time.sleep(1)  # slow down guessing
            return _resp(401, {"error": "Incorrect PIN."})
        return _resp(200, {"session": common.new_session(calls.HOLDER), "holder": calls.HOLDER})
    if path == "/api/calls" or path.startswith("/api/calls/"):
        auth = (event.get("headers") or {}).get("authorization", "")
        holder = common.session_holder(auth[7:] if auth.lower().startswith("bearer ") else "")
        if not holder:
            return _resp(401, {"error": "Sign in with your PIN."})
        if path == "/api/calls":
            return _resp(200, {"calls": calls.list_calls(holder)})
        call = calls.get_call(path.rsplit("/", 1)[-1], holder)
        if not call:
            return _resp(404, {"error": "Call not found."})
        for c in call["credentials"]:
            item = common.load_by_ref(c.get("ref"))
            c["title"] = item.get("title") if item else None
            c["available"] = bool(item)
            c["code_active"] = bool(common.load_credential(c["code"]))
        return _resp(200, call)
    if path == "/verify" or path.startswith("/v/"):
        return _resp(200, VERIFY_HTML, "text/html; charset=utf-8")
    if path in ("/wallet", "/wallet/"):
        return _resp(200, WALLET_HTML, "text/html; charset=utf-8")
    if path in ("/", "/index.html"):
        return _resp(200, landing.LANDING_HTML, "text/html; charset=utf-8")
    return _resp(404, {"error": "not found"})


_FONTS = """<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700&family=Sora:wght@500;600;700&display=swap" rel="stylesheet">"""

_STYLE = _FONTS + """
<style>
:root{--bg:#f6f4ef;--ink:#16181d;--muted:#5d6470;--card:#fff;--line:#e4e0d6;--accent:#0b5c4a;--ok:#11734f;--bad:#a1261b}
*{box-sizing:border-box}body{margin:0;font:16px/1.55 Manrope,system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
h1,h2,h3,header b,.vc b,input.code{font-family:Sora,Manrope,system-ui,sans-serif;letter-spacing:-.01em}
main{max-width:640px;margin:0 auto;padding:32px 20px 64px}
header{display:flex;align-items:baseline;gap:10px;margin-bottom:24px}
header b{font-size:22px;letter-spacing:.2px}header span{color:var(--muted);font-size:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin:16px 0}
.banner{background:#fff6e0;border:1px solid #f0dca8;border-radius:10px;padding:10px 14px;font-size:14px;color:#6b5414}
label{display:block;font-size:14px;color:var(--muted);margin-bottom:6px}
input,textarea{width:100%;font:inherit;padding:12px 14px;border:1px solid var(--line);border-radius:10px;background:#fff}
input.code{font-size:32px;font-weight:700;line-height:1;letter-spacing:14px;max-width:220px;text-align:center}
input.code::placeholder{color:#CDD2CC}
button{font:600 15px/1 inherit;padding:12px 18px;border:0;border-radius:10px;background:var(--accent);color:#fff;cursor:pointer;margin-top:12px}
button.ghost{background:transparent;color:var(--accent);border:1px solid var(--accent)}
.claim{display:flex;gap:12px;align-items:flex-start;padding:12px 0;border-top:1px solid var(--line)}
.claim:first-of-type{border-top:0}.claim input{width:auto;margin-top:5px}
.meta{color:var(--muted);font-size:14px}.err{color:var(--bad)}
.badge{display:inline-block;font-weight:700;padding:6px 12px;border-radius:999px}
.badge.ok{background:#e3f3ec;color:var(--ok)}.badge.bad{background:#f8e5e3;color:var(--bad)}
code.tok{display:block;word-break:break-all;font-size:12px;background:#f3f1ea;padding:10px;border-radius:8px;max-height:120px;overflow:auto}
#qr{margin-top:14px}#qr img,#qr canvas{border:8px solid #fff}
a{color:var(--accent)}
</style>"""

_EXTRA_STYLE = """
<style>
.tabs{display:flex;gap:6px;margin:18px 0 4px}
.tab{background:transparent;color:var(--muted);border:1px solid var(--line);margin:0;padding:9px 14px}
.tab.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 0;border-top:1px solid var(--line);cursor:pointer}
.row:first-child{border-top:0}.row:hover b{text-decoration:underline}
.live{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:700;color:#b42318}
.live:before{content:"";width:8px;height:8px;border-radius:50%;background:#e5484d;animation:pulse 1.2s infinite}
@keyframes pulse{0%{opacity:1}50%{opacity:.25}100%{opacity:1}}
.pill{font-size:12px;font-weight:600;padding:3px 9px;border-radius:999px;background:#eef0f3;color:var(--muted)}
.bubbles{display:flex;flex-direction:column;gap:8px;max-height:360px;overflow:auto;padding:4px 2px}
.bub{max-width:85%;padding:9px 12px;border-radius:12px;font-size:15px}
.bub.caller{align-self:flex-end;background:#e7f1ee}.bub.agent{align-self:flex-start;background:#f3f1ea}
.bub small{display:block;color:var(--muted);font-size:11px;margin-top:2px}
.vc{border:1px solid var(--line);border-radius:12px;padding:14px;margin-top:10px;background:linear-gradient(135deg,#0b5c4a 0%,#13795f 100%);color:#fff}
.vc .meta{color:#d5efe6}.vc button{background:#fff;color:var(--accent);margin-top:10px}
.origin{display:flex;gap:8px;align-items:center;background:#eef6f3;border:1px solid #cfe6dd;border-radius:10px;padding:10px 12px;font-size:14px;margin-top:10px}
a.back{display:inline-block;margin-bottom:6px;cursor:pointer}
</style>"""

WALLET_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tshepo wallet</title>""" + _STYLE + _EXTRA_STYLE + """
<script src="https://cdn.jsdelivr.net/npm/qrcodejs@1.0.0/qrcode.min.js"></script></head><body><main>
<header><a href="/" style="color:inherit;text-decoration:none"><b>Tshepo</b></a><span>wallet · bank-attested financial credentials</span></header>
<div class="banner">Demo only: credentials here are computed from open-banking <b>sandbox</b> (mock) data.</div>
<div class="tabs"><button class="tab on" id="tabCalls" onclick="show('calls')">My calls</button>
<button class="tab" id="tabCode" onclick="show('code')">Open with code</button></div>

<section id="calls">
  <div class="card" id="login">
    <label for="pin">Holder PIN</label>
    <input id="pin" type="password" inputmode="numeric" autocomplete="off" placeholder="••••••">
    <button onclick="login()">Show my calls</button>
    <p id="loginErr" class="err"></p>
  </div>
  <div class="card" id="callList" hidden><b>Calls with Lebone Private Bank</b>
    <p class="meta" style="margin:2px 0 6px">Live calls update automatically. Credentials issued on a call appear under it.</p>
    <div id="callRows"><p class="meta">No calls yet. Call the demo line to start one.</p></div></div>
  <div id="callDetail" hidden>
    <a class="back" onclick="closeCall()">← All calls</a>
    <div class="card"><div style="display:flex;justify-content:space-between;align-items:center">
      <b id="callTitle"></b><span id="callStatus"></span></div>
      <div class="meta" id="callMeta"></div></div>
    <div class="card"><b>Conversation</b><div class="bubbles" id="turns"></div></div>
    <div class="card"><b>Credentials from this call</b><div id="callCreds"><p class="meta">None issued on this call yet.</p></div></div>
  </div>
</section>

<section id="code" hidden>
  <div class="card" id="enter">
    <label for="codeIn">Code from your call</label>
    <input id="codeIn" class="code" maxlength="4" inputmode="numeric" pattern="[0-9]{4}" placeholder="0000" autocomplete="one-time-code" aria-describedby="codeHelp">
    <p class="meta" id="codeHelp" style="margin:8px 0 0">The 4-digit code the assistant read out. It works for 24 hours.</p>
    <button onclick="openCred(document.getElementById('codeIn').value)">Open credential</button>
    <p id="enterErr" class="err"></p>
  </div>
</section>

<section id="cred" hidden>
  <a class="back" onclick="backFromCred()">← Back</a>
  <div class="card">
    <div class="meta">Issued by <span id="iss"></span></div>
    <h2 id="title" style="margin:6px 0 2px"></h2>
    <div class="meta" id="dates"></div>
    <div class="origin" id="origin" hidden></div>
  </div>
  <div class="card">
    <b>Choose what to share</b>
    <p class="meta" style="margin-top:4px">Unticked claims are removed cryptographically; a verifier can't see them or count them.</p>
    <div id="claims"></div>
    <button onclick="share()">Create presentation</button>
  </div>
  <div class="card" id="shareCard" hidden>
    <b>Share with a verifier</b>
    <p class="meta">Scan the QR code or send the link (valid 30 days). It opens the verifier with only the claims you chose.</p>
    <div id="qr"></div>
    <p><a id="verifyLink" target="_blank"></a></p>
    <code class="tok" id="tok"></code>
    <button class="ghost" onclick="navigator.clipboard.writeText(document.getElementById('tok').textContent)">Copy token</button>
  </div>
</section>
<p class="meta">Verifier? <a href="/verify">Check a credential</a> · <a href="/.well-known/did.json">Issuer DID</a></p>
</main><script>
let REF="",SESSION=sessionStorage.getItem("tshepo_session")||"",OPEN_CALL=null,LAST="calls",timer=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const day=t=>new Date(t*1000).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"});
const when=t=>new Date(t*1000).toLocaleString(undefined,{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
const clock=t=>new Date(t*1000).toLocaleTimeString(undefined,{hour:"2-digit",minute:"2-digit",second:"2-digit"});
const statusBadge=s=>s==="active"?'<span class="live">Live</span>':`<span class="pill">${s==="transferred"?"Transferred to banker":"Ended"}</span>`;
function show(tab){
  ["calls","code","cred"].forEach(id=>$(id).hidden=id!==tab);
  $("tabCalls").classList.toggle("on",tab==="calls");$("tabCode").classList.toggle("on",tab==="code");
  if(tab!=="cred")LAST=tab;
  if(tab==="calls"&&SESSION)refreshCalls();
}
async function api(path){
  const r=await fetch(path,{headers:{Authorization:"Bearer "+SESSION}});
  if(r.status===401){SESSION="";sessionStorage.removeItem("tshepo_session");$("login").hidden=false;$("callList").hidden=true;$("callDetail").hidden=true;throw new Error("auth");}
  return r.json();
}
async function login(){
  const r=await fetch("/api/holder/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({pin:$("pin").value})});
  const j=await r.json();
  if(!r.ok){$("loginErr").textContent=j.error;return;}
  SESSION=j.session;sessionStorage.setItem("tshepo_session",SESSION);$("pin").value="";$("loginErr").textContent="";
  refreshCalls();
}
async function refreshCalls(){
  if(!SESSION)return;
  $("login").hidden=true;
  if(OPEN_CALL){return refreshCall();}
  $("callList").hidden=false;$("callDetail").hidden=true;
  let j;try{j=await api("/api/calls");}catch(e){return;}
  $("callRows").innerHTML=j.calls.length?j.calls.map(c=>`<div class="row" onclick="openCall('${esc(c.id)}')">
     <div><b>${c.channel==="CHAT"?"Chat":"Phone call"} · ${when(c.started_at)}</b><br>
     <span class="meta">${esc(c.caller)} · ${c.credentials.length} credential${c.credentials.length===1?"":"s"}</span></div>
     ${statusBadge(c.status)}</div>`).join(""):'<p class="meta">No calls yet. Call the demo line to start one.</p>';
  schedule(j.calls.some(c=>c.status==="active")?2500:6000);
}
function schedule(ms){clearTimeout(timer);if(!$("calls").hidden)timer=setTimeout(refreshCalls,ms);}
function openCall(id){OPEN_CALL=id;refreshCalls();}
function closeCall(){OPEN_CALL=null;refreshCalls();}
async function refreshCall(){
  $("callList").hidden=true;$("callDetail").hidden=false;
  let c;try{c=await api("/api/calls/"+encodeURIComponent(OPEN_CALL));}catch(e){return;}
  if(c.error){$("callTitle").textContent=c.error;return;}
  $("callTitle").textContent=(c.channel==="CHAT"?"Chat":"Phone call")+" · "+when(c.started_at);
  $("callStatus").innerHTML=statusBadge(c.status);
  $("callMeta").textContent=`From ${c.caller} · call reference ${c.id.slice(0,8)}`;
  const box=$("turns"),atBottom=box.scrollHeight-box.scrollTop-box.clientHeight<40;
  box.innerHTML=c.turns.map(t=>`<div class="bub ${t.role}">${esc(t.text)}<small>${t.role==="caller"?"You":"Lebone assistant"} · ${clock(t.t)}</small></div>`).join("");
  if(atBottom)box.scrollTop=box.scrollHeight;
  $("callCreds").innerHTML=c.credentials.length?c.credentials.map(v=>`<div class="vc">
     <div class="meta">Issued ${clock(v.t)} during this call · ${v.code_active?"code "+esc(v.code)+" active":"code expired, still yours here"}</div>
     <b>${esc(v.title||"Lebone financial claims")}</b><div>${v.labels.map(esc).join("<br>")}</div>
     ${v.available&&v.ref?`<button onclick="openRef('${esc(v.ref)}')">Open &amp; share</button>`:'<div class="meta">Expired</div>'}</div>`).join("")
     :'<p class="meta">None issued on this call yet.</p>';
  schedule(c.status==="active"?2000:8000);
}
async function openCred(code){
  const digits=String(code).replace(/\\D/g,"");
  if(digits.length!==4){$("enterErr").textContent="Enter the 4-digit code from your call.";show("code");return;}
  return loadCred("/api/credential?code="+digits);
}
function openRef(ref){return loadCred("/api/credential?ref="+encodeURIComponent(ref));}
async function loadCred(url){
  const r=await fetch(url);
  const j=await r.json();
  if(!r.ok){$("enterErr").textContent=j.error||"Not found";show("code");return;}
  REF=j.ref;$("enterErr").textContent="";
  clearTimeout(timer);show("cred");$("shareCard").hidden=true;
  $("iss").textContent=j.issuer;$("title").textContent=j.title;
  $("dates").textContent="Issued "+day(j.issued_at)+" · valid until "+day(j.valid_until)+(j.purpose?" · "+j.purpose:"");
  const o=$("origin");
  if(j.call){o.hidden=false;o.innerHTML=`📞 Issued during your ${j.call.channel==="CHAT"?"chat":"call"} with Lebone Private Bank`
     +(j.call.started_at?` on ${when(j.call.started_at)}`:"")+(j.call.caller?` · ${esc(j.call.caller)}`:"")
     +(SESSION?` · <a onclick="viewCall('${esc(j.call.id)}')" style="cursor:pointer">view call</a>`:"");}
  else{o.hidden=true;}
  $("claims").innerHTML=j.claims.map(c=>
    `<label class="claim"><input type="checkbox" value="${esc(c.name)}" checked><span><b>${esc(c.label)}</b><br><span class="meta">Based on ${c.period_months} month(s) of data</span></span></label>`).join("");
}
function viewCall(id){OPEN_CALL=id;show("calls");}
function backFromCred(){show(LAST);}
async function share(){
  const names=[...document.querySelectorAll("#claims input:checked")].map(i=>i.value);
  if(!names.length){alert("Select at least one claim");return;}
  const r=await fetch("/api/present",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ref:REF,disclose:names})});
  const j=await r.json();
  const url=j.link||(location.origin+"/verify#"+j.token);
  $("shareCard").hidden=false;$("tok").textContent=j.token;
  const a=$("verifyLink");a.href=url;a.textContent=url;
  const q=$("qr");q.innerHTML="";
  try{new QRCode(q,{text:url,width:200,height:200,correctLevel:QRCode.CorrectLevel.M});}catch(e){q.textContent="(QR unavailable, use the link)";}
}
$("codeIn").addEventListener("keydown",e=>{if(e.key==="Enter")openCred($("codeIn").value);});
$("pin").addEventListener("keydown",e=>{if(e.key==="Enter")login();});
show("calls");
</script></body></html>"""

VERIFY_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tshepo verifier</title>""" + _STYLE + """
</head><body><main>
<header><a href="/" style="color:inherit;text-decoration:none"><b>Tshepo</b></a><span>verifier</span></header>
<div class="card">
  <label for="tok">SD-JWT presentation</label>
  <textarea id="tok" rows="5" placeholder="eyJ...~...~"></textarea>
  <button onclick="verify()">Verify</button>
</div>
<div class="card" id="out" hidden></div>
<p class="meta">API: <code>POST /api/verify {"token": "..."}</code> · keys at <a href="/.well-known/jwks.json">/.well-known/jwks.json</a></p>
</main><script>
const fmt=t=>t?new Date(t*1000).toLocaleString():"";
const label=c=>({BALANCE:"Available balance",INFLOW:"Average monthly inflow",SALARY:"Months with salary-sized credit",NO_OVERDRAFT:"No overdraft"}[c.type]||c.type)
  +(c.type==="NO_OVERDRAFT"?"":" ≥ "+(c.type==="SALARY"?c.threshold:"R"+Number(c.threshold).toLocaleString()));
async function verify(){
  const token=document.getElementById("tok").value.trim();if(!token)return;
  const r=await fetch("/api/verify",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({token})});
  const j=await r.json();const o=document.getElementById("out");o.hidden=false;
  o.innerHTML=`<span class="badge ${j.valid?"ok":"bad"}">${j.valid?"VALID":"INVALID"}</span>`
   +(j.valid?"":` <span class="meta">${j.reason||""}</span>`)
   +(j.demo?`<p class="banner" style="margin-top:12px">Demo credential from open-banking sandbox (mock) data.</p>`:"")
   +(j.issued_via?`<p class="meta">📞 Issued during a phone call (${j.issued_via})</p>`:"")
   +`<p class="meta">Issuer ${j.issuer||"?"} · expires ${fmt(j.expires_at)} · checked ${fmt(j.verified_at)}</p>`
   +(j.disclosed_claims||[]).map(c=>`<div class="claim"><span>${c.met?"✓":"✗"}</span><b>${label(c)}</b></div>`).join("")
   +((j.disclosed_claims||[]).length?"":`<p class="meta">No claims disclosed.</p>`);
}
if(location.pathname.startsWith("/v/")){
  fetch("/api/presentation/"+location.pathname.split("/").pop()).then(r=>r.json().then(j=>({ok:r.ok,j}))).then(({ok,j})=>{
    if(!ok){const o=document.getElementById("out");o.hidden=false;o.innerHTML=`<span class="badge bad">NOT FOUND</span> <span class="meta">${j.error}</span>`;return;}
    document.getElementById("tok").value=j.token;verify();});
}else if(location.hash.length>1){document.getElementById("tok").value=decodeURIComponent(location.hash.slice(1));verify();}
</script></body></html>"""
