"""Tshepo demo wallet + verifier, served from a Lambda function URL.

GET  /                         wallet page (enter the code read out on the call)
GET  /verify                   verifier page (paste a token, or open /verify#<token>)
GET  /.well-known/did.json     did:web document for the issuer
GET  /.well-known/jwks.json    issuer public key (JWKS)
GET  /api/credential?code=X    credential summary + claim list for the wallet
POST /api/present              {"code", "disclose": [claim names]} -> {"token", "link"}
GET  /v/<id>                   verifier page for a stored presentation (short link for QR)
GET  /api/presentation/<id>    -> {"token"}
POST /api/verify               {"token"} -> verification result
"""

import base64
import json
import time

import common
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


def _summary(item):
    return {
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
        "expires_at": p.get("exp"),
        "disclosed_claims": list(result["claims"].values()),
        "verified_at": int(time.time()),
    }


def lambda_handler(event, context):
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
        item = common.load_credential(qs.get("code"))
        if not item:
            return _resp(404, {"error": "No credential found for that code."})
        return _resp(200, _summary(item))
    if path == "/api/present" and method == "POST":
        body = _body(event)
        item = common.load_credential(body.get("code"))
        if not item:
            return _resp(404, {"error": "No credential found for that code."})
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
    if path == "/verify" or path.startswith("/v/"):
        return _resp(200, VERIFY_HTML, "text/html; charset=utf-8")
    if path in ("/", "/index.html"):
        return _resp(200, WALLET_HTML, "text/html; charset=utf-8")
    return _resp(404, {"error": "not found"})


_STYLE = """
<style>
:root{--bg:#f6f4ef;--ink:#16181d;--muted:#5d6470;--card:#fff;--line:#e4e0d6;--accent:#0b5c4a;--ok:#11734f;--bad:#a1261b}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
main{max-width:640px;margin:0 auto;padding:32px 20px 64px}
header{display:flex;align-items:baseline;gap:10px;margin-bottom:24px}
header b{font-size:22px;letter-spacing:.2px}header span{color:var(--muted);font-size:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px;margin:16px 0}
.banner{background:#fff6e0;border:1px solid #f0dca8;border-radius:10px;padding:10px 14px;font-size:14px;color:#6b5414}
label{display:block;font-size:14px;color:var(--muted);margin-bottom:6px}
input,textarea{width:100%;font:inherit;padding:12px 14px;border:1px solid var(--line);border-radius:10px;background:#fff}
input.code{font:600 24px/1 ui-monospace,Menlo,monospace;letter-spacing:6px;text-transform:uppercase}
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

WALLET_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tshepo wallet</title>""" + _STYLE + """
<script src="https://cdn.jsdelivr.net/npm/qrcodejs@1.0.0/qrcode.min.js"></script></head><body><main>
<header><b>Tshepo</b><span>wallet · bank-attested financial credentials</span></header>
<div class="banner">Demo only: credentials here are computed from Investec <b>sandbox</b> (mock) data.</div>
<div class="card" id="enter">
  <label for="code">Code from your call with Investec</label>
  <input id="code" class="code" maxlength="7" placeholder="ABC-123" autocomplete="off">
  <button onclick="openCred()">Open credential</button>
  <p id="enterErr" class="err"></p>
</div>
<div id="cred" hidden>
  <div class="card">
    <div class="meta">Issued by <span id="iss"></span></div>
    <h2 id="title" style="margin:6px 0 2px"></h2>
    <div class="meta" id="dates"></div>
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
</div>
<p class="meta">Verifier? <a href="/verify">Check a credential</a> · <a href="/.well-known/did.json">Issuer DID</a></p>
</main><script>
let CODE="";
const fmt=t=>new Date(t*1000).toLocaleDateString(undefined,{day:"numeric",month:"short",year:"numeric"});
async function openCred(){
  CODE=document.getElementById("code").value.trim();
  const r=await fetch("/api/credential?code="+encodeURIComponent(CODE));
  const j=await r.json();
  if(!r.ok){document.getElementById("enterErr").textContent=j.error||"Not found";return;}
  document.getElementById("enter").hidden=true;document.getElementById("cred").hidden=false;
  document.getElementById("iss").textContent=j.issuer;
  document.getElementById("title").textContent=j.title;
  document.getElementById("dates").textContent="Issued "+fmt(j.issued_at)+" · valid until "+fmt(j.valid_until)+(j.purpose?" · "+j.purpose:"");
  document.getElementById("claims").innerHTML=j.claims.map(c=>
    `<label class="claim"><input type="checkbox" value="${c.name}" checked><span><b>${c.label}</b><br><span class="meta">Based on ${c.period_months} month(s) of data</span></span></label>`).join("");
}
async function share(){
  const names=[...document.querySelectorAll("#claims input:checked")].map(i=>i.value);
  if(!names.length){alert("Select at least one claim");return;}
  const r=await fetch("/api/present",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code:CODE,disclose:names})});
  const j=await r.json();
  const url=j.link||(location.origin+"/verify#"+j.token);
  document.getElementById("shareCard").hidden=false;
  document.getElementById("tok").textContent=j.token;
  const a=document.getElementById("verifyLink");a.href=url;a.textContent=url;
  const q=document.getElementById("qr");q.innerHTML="";
  try{new QRCode(q,{text:url,width:200,height:200,correctLevel:QRCode.CorrectLevel.M});}catch(e){q.textContent="(QR unavailable, use the link)";}
}
document.getElementById("code").addEventListener("keydown",e=>{if(e.key==="Enter")openCred();});
</script></body></html>"""

VERIFY_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tshepo verifier</title>""" + _STYLE + """
</head><body><main>
<header><b>Tshepo</b><span>verifier</span></header>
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
   +(j.demo?`<p class="banner" style="margin-top:12px">Demo credential from Investec sandbox (mock) data.</p>`:"")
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
