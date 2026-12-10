"""Tshepo landing page (served at /). Static HTML; the wallet lives at /wallet."""

DEMO_NUMBER_DISPLAY = "+1 440 691 1030"
DEMO_NUMBER_TEL = "+14406911030"

LANDING_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tshepo: proof of funds from one phone call</title>
<meta name="description" content="Call your bank's assistant, ask for proof, and get a bank-attested credential that shows a landlord or lender only the fact they need. No statements, no amounts.">
<meta property="og:title" content="Tshepo: proof of funds from one phone call">
<meta property="og:description" content="Share the fact, not your statements. A voice assistant issues verifiable financial credentials you control.">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%235B3FA8'/%3E%3Cpath d='M9 16.5l4.5 4.5L23 11.5' stroke='%23fff' stroke-width='3.2' fill='none' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Public+Sans:ital,wght@0,400;0,600;0,700;1,400&family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700;12..96,800&display=swap" rel="stylesheet">
<style>
:root{
  --mist:#EEF1EC; --paper:#FAFBF8; --ink:#16231C; --ink-2:#3C4A42; --muted:#5F6D65;
  --rule:#D3DAD3; --jac:#5B3FA8; --jac-deep:#432C85; --jac-soft:#E9E3F7;
  --bush:#2E6A4B; --bush-soft:#DCEBE2; --sun:#E9B949;
  --display:"Bricolage Grotesque", "Helvetica Neue", Arial, sans-serif;
  --body:"Public Sans", "Helvetica Neue", Arial, sans-serif;
  --wrap:1160px;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--mist);color:var(--ink);font:18px/1.6 var(--body);-webkit-font-smoothing:antialiased;font-variant-numeric:lining-nums}
a{color:var(--jac)}
a:focus-visible,button:focus-visible{outline:3px solid var(--jac);outline-offset:3px;border-radius:6px}
.wrap{max-width:var(--wrap);margin:0 auto;padding:0 28px}
h1,h2,h3{font-family:var(--display);letter-spacing:-.02em;margin:0;color:var(--ink)}
h1{font-size:clamp(2.6rem,5.6vw,4.6rem);line-height:1.02;font-weight:800;font-variation-settings:"opsz" 96}
h2{font-size:clamp(2rem,3.6vw,3rem);line-height:1.08;font-weight:700;max-width:18ch}
h3{font-size:1.3rem;line-height:1.25;font-weight:700}
p{margin:0}
.lede{font-size:1.25rem;line-height:1.55;color:var(--ink-2);max-width:34em}
.sub{color:var(--muted);max-width:38em}
section{padding:112px 0}
.skip{position:absolute;left:-999px}.skip:focus{left:16px;top:16px;background:#fff;padding:8px 12px;z-index:10}

/* nav */
nav{position:sticky;top:0;z-index:5;background:rgba(238,241,236,.88);backdrop-filter:saturate(1.4) blur(10px);border-bottom:1px solid transparent}
nav.scrolled{border-bottom-color:var(--rule)}
.navin{display:flex;align-items:center;justify-content:space-between;height:72px}
.brand{display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--ink);font:800 1.45rem var(--display);letter-spacing:-.03em}
.brand i{width:28px;height:28px;border-radius:8px;background:var(--jac);display:grid;place-items:center}
.navlinks{display:flex;gap:28px;align-items:center}
.navlinks a{color:var(--ink-2);text-decoration:none;font-size:.98rem}
.navlinks a:hover{color:var(--ink)}
.btn{display:inline-flex;align-items:center;gap:10px;font:700 1rem var(--body);text-decoration:none;border-radius:999px;padding:14px 22px;border:2px solid transparent;cursor:pointer;transition:background .15s,color .15s,border-color .15s}
.btn.primary{background:var(--jac);color:#fff}.btn.primary:hover{background:var(--jac-deep)}
.btn.line{border-color:var(--ink);color:var(--ink);background:transparent}.btn.line:hover{background:var(--ink);color:var(--mist)}
.btn.small{padding:10px 16px;font-size:.95rem}
.navlinks .btn.small{color:#fff}

/* hero */
.hero{padding:72px 0 96px}
.herogrid{display:grid;grid-template-columns:1.05fr .95fr;gap:64px;align-items:center}
.hero .lede{margin-top:26px}
.ctas{display:flex;flex-wrap:wrap;gap:14px;margin-top:36px}
.note{margin-top:22px;font-size:.95rem;color:var(--muted)}
.note b{color:var(--ink-2)}

/* the call -> credential stage */
.stage{position:relative;background:var(--ink);border-radius:28px;padding:26px 26px 30px;color:#E7ECE8;box-shadow:0 40px 80px -40px rgba(22,35,28,.55);min-height:560px}
.callbar{display:flex;align-items:center;justify-content:space-between;padding-bottom:18px;border-bottom:1px solid rgba(255,255,255,.12);font-size:.95rem}
.callbar b{font-family:var(--display);font-size:1.05rem;color:#fff}
.livedot{display:inline-flex;align-items:center;gap:8px;color:#FF8C7A;font-weight:700}
.livedot:before{content:"";width:9px;height:9px;border-radius:50%;background:#FF6B57;box-shadow:0 0 0 0 rgba(255,107,87,.6);animation:ping 1.6s infinite}
@keyframes ping{0%{box-shadow:0 0 0 0 rgba(255,107,87,.55)}80%,100%{box-shadow:0 0 0 12px rgba(255,107,87,0)}}
.timer{font-variant-numeric:tabular-nums;color:#A9B5AE}
.turns{display:flex;flex-direction:column;gap:12px;margin-top:20px}
.turn{max-width:86%;padding:12px 16px;border-radius:18px;font-size:1rem;line-height:1.45;opacity:0;transform:translateY(8px);transition:opacity .45s ease,transform .45s ease}
.turn.on{opacity:1;transform:none}
.turn.you{align-self:flex-end;background:#2B3B33;border-bottom-right-radius:6px}
.turn.bot{align-self:flex-start;background:#F3F5F2;color:var(--ink);border-bottom-left-radius:6px}
.turn small{display:block;font-size:.78rem;opacity:.65;margin-bottom:2px}
.working{align-self:flex-start;font-size:.9rem;color:#A9B5AE;display:flex;gap:8px;align-items:center;opacity:0;transition:opacity .3s}
.working.on{opacity:1}
.working span{display:inline-block;width:6px;height:6px;border-radius:50%;background:#A9B5AE;animation:blink 1s infinite}
.working span:nth-child(2){animation-delay:.15s}.working span:nth-child(3){animation-delay:.3s}
@keyframes blink{0%,100%{opacity:.25}50%{opacity:1}}

.vc{position:relative;margin-top:18px;border-radius:20px;padding:22px 22px 20px;color:#fff;overflow:hidden;
  background:radial-gradient(120% 140% at 100% 0%,#7A5CCB 0%,var(--jac) 42%,var(--jac-deep) 100%);
  opacity:0;transform:translateY(24px) rotate(-1.5deg) scale(.96);transition:opacity .6s ease,transform .7s cubic-bezier(.2,.9,.25,1.15)}
.vc.on{opacity:1;transform:none}
.vc:after{content:"";position:absolute;inset:0;background:linear-gradient(110deg,transparent 30%,rgba(255,255,255,.22) 45%,transparent 60%);transform:translateX(-120%)}
.vc.on:after{animation:sheen 1.4s .5s ease-out 1 forwards}
@keyframes sheen{to{transform:translateX(120%)}}
.vchead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.vchead b{font:700 1.15rem var(--display)}
.chip{width:38px;height:28px;border-radius:6px;background:linear-gradient(135deg,#F6DC8E,var(--sun) 55%,#C7962A);flex:none}
.claims{list-style:none;padding:0;margin:16px 0 14px;display:grid;gap:8px}
.claims li{display:flex;gap:10px;align-items:center;font-size:1rem}
.tick{width:22px;height:22px;border-radius:50%;background:rgba(255,255,255,.18);display:grid;place-items:center;flex:none}
.vcfoot{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;font-size:.85rem;color:rgba(255,255,255,.8);border-top:1px solid rgba(255,255,255,.22);padding-top:12px}
.code{font:700 1.15rem var(--display);letter-spacing:.12em;color:#fff}
.replay{position:absolute;right:22px;bottom:-46px;background:none;border:0;color:var(--muted);font:700 .92rem var(--body);cursor:pointer;padding:6px}
.replay:hover{color:var(--ink)}

/* contrast */
.contrast{background:var(--paper);border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.cgrid{display:grid;grid-template-columns:1fr 1fr;gap:56px;margin-top:56px;align-items:start}
.cgrid h3{margin-bottom:16px}
.statement{background:#fff;border:1px solid var(--rule);border-radius:10px;padding:18px 20px;font-size:.86rem;color:var(--ink-2);box-shadow:8px 8px 0 -1px var(--mist),8px 8px 0 0 var(--rule)}
.statement table{width:100%;border-collapse:collapse}
.statement th{text-align:left;font-weight:700;color:var(--ink);padding:6px 0;border-bottom:1px solid var(--rule)}
.statement td{padding:6px 0;border-bottom:1px dashed #E3E8E3}
.statement td:last-child,.statement th:last-child{text-align:right;font-variant-numeric:tabular-nums}
.statement .who{display:flex;justify-content:space-between;margin-bottom:12px;color:var(--muted)}
.exposed{margin-top:18px;color:#8A3B2E;font-size:.98rem}
.oneline{border-radius:18px;background:var(--bush-soft);border:1px solid #BFD9C9;padding:26px 26px 24px}
.oneline .fact{display:flex;gap:14px;align-items:center;font:700 1.45rem/1.25 var(--display);color:var(--ink)}
.oneline .seal{width:44px;height:44px;border-radius:50%;background:var(--bush);display:grid;place-items:center;flex:none}
.oneline p{margin-top:14px;color:var(--ink-2)}
.kept{margin-top:18px;color:var(--bush);font-size:.98rem}

/* steps */
.steps{list-style:none;padding:0;margin:56px 0 0;display:grid;grid-template-columns:repeat(4,1fr);gap:0;counter-reset:s;border-top:2px solid var(--ink)}
.steps li{padding:26px 26px 0 0;counter-increment:s}
.steps li:before{content:counter(s);display:block;font:800 3.4rem/1 var(--display);color:var(--jac);margin-bottom:16px;font-variation-settings:"opsz" 96}
.steps h3{margin-bottom:10px}
.steps p{color:var(--ink-2)}
.say{display:block;margin-top:12px;font-style:italic;color:var(--ink)}

/* claims list */
.provegrid{display:grid;grid-template-columns:.9fr 1.1fr;gap:64px;align-items:start}
.prove{list-style:none;padding:0;margin:0;border-top:1px solid var(--rule)}
.prove li{display:grid;grid-template-columns:1fr auto;gap:6px 24px;padding:22px 0;border-bottom:1px solid var(--rule)}
.prove b{font:700 1.18rem var(--display)}
.prove span{color:var(--muted);grid-column:1}
.prove em{grid-row:1/3;grid-column:2;align-self:center;font-style:normal;font-size:.9rem;color:var(--jac);background:var(--jac-soft);padding:6px 12px;border-radius:999px;white-space:nowrap}

/* privacy */
.privacy{background:var(--ink);color:#DDE4DF}
.privacy h2{color:#fff}
.privacy .sub{color:#A9B5AE}
.pgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:44px 48px;margin-top:56px}
.pgrid h3{color:#fff;margin-bottom:8px;font-size:1.15rem}
.pgrid p{color:#B6C2BB;font-size:1rem}
.pgrid div{border-left:2px solid var(--jac);padding-left:18px}

/* verifiers */
.vgrid{display:grid;grid-template-columns:1fr 1fr;gap:56px;align-items:start}
.vgrid ul{padding-left:20px;color:var(--ink-2);margin:22px 0 28px}
.vgrid li{margin:6px 0}
pre{margin:0;background:#0F1914;color:#D6E2DA;border-radius:16px;padding:22px 24px;overflow:auto;font:14px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace}
pre .k{color:#B9A6F0}pre .s{color:#9BD3B3}pre .c{color:#7D8C84}

/* architecture */
.arch{background:var(--paper);border-top:1px solid var(--rule)}
.flow{display:flex;align-items:stretch;margin-top:48px;overflow-x:auto;padding-bottom:8px}
.node{flex:1 0 150px;padding:18px 18px 16px;border:1px solid var(--rule);background:#fff;border-radius:12px}
.node b{display:block;font:700 1rem var(--display)}
.node span{display:block;font-size:.88rem;color:var(--muted);margin-top:4px}
.node.key{border-color:var(--jac);box-shadow:inset 0 0 0 1px var(--jac)}
.join{flex:0 0 30px;display:grid;place-items:center;color:var(--muted)}
.archnote{margin-top:26px;color:var(--muted);font-size:.98rem;max-width:56em}

/* try */
.trybox{display:grid;grid-template-columns:1.1fr .9fr;gap:56px;align-items:center;background:var(--jac);color:#EFEAFB;border-radius:28px;padding:56px}
.trybox h2{color:#fff}
.trybox ol{margin:22px 0 0;padding-left:22px;font-size:1.05rem}
.trybox li{margin:10px 0}
.trybox .num{font:800 clamp(2rem,3.4vw,2.8rem)/1 var(--display);color:#fff;letter-spacing:-.01em;text-decoration:none;display:block;margin:10px 0 18px}
.trybox .btn.light{background:#fff;color:var(--jac-deep)}
.trybox .btn.ghost{border-color:#fff;color:#fff}
.trybox .btn.ghost:hover{background:#fff;color:var(--jac-deep)}
.trybox small{display:block;margin-top:16px;color:#D9CFF5}

footer{padding:56px 0 64px;color:var(--muted);font-size:.95rem}
.fgrid{display:flex;justify-content:space-between;gap:32px;flex-wrap:wrap;border-top:1px solid var(--rule);padding-top:28px}
.fgrid p{max-width:44em}
.fgrid nav{position:static;background:none;backdrop-filter:none;display:flex;gap:22px}

@media (max-width:980px){
  .herogrid,.cgrid,.provegrid,.vgrid,.trybox{grid-template-columns:1fr}
  .steps{grid-template-columns:1fr 1fr}.pgrid{grid-template-columns:1fr 1fr}
  .stage{min-height:0}.trybox{padding:36px 28px}
  section{padding:84px 0}
}
@media (max-width:640px){
  body{font-size:17px}
  .navlinks a:not(.btn){display:none}
  .steps,.pgrid{grid-template-columns:1fr}
  .steps li{padding-right:0}
  .flow{flex-direction:column}.join{transform:rotate(90deg);height:26px}
  .prove li{grid-template-columns:1fr}.prove em{grid-row:auto;grid-column:1;justify-self:start}
}
@media (prefers-reduced-motion:reduce){
  html{scroll-behavior:auto}
  .turn,.vc,.working{transition:none}
  .vc.on:after,.livedot:before,.working span{animation:none}
}
</style>
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<nav id="nav"><div class="wrap navin">
  <a class="brand" href="/" aria-label="Tshepo home"><i aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7" stroke="#fff" stroke-width="3.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></i>Tshepo</a>
  <div class="navlinks">
    <a href="#how">How it works</a>
    <a href="#privacy">Privacy</a>
    <a href="#verifiers">For verifiers</a>
    <a class="btn primary small" href="/wallet">Open your wallet</a>
  </div>
</div></nav>

<main id="main">
<section class="hero"><div class="wrap herogrid">
  <div>
    <h1>Prove you can afford it. Keep your statements to yourself.</h1>
    <p class="lede">Call your bank's assistant and ask for proof. Tshepo checks your account and puts a signed credential in your wallet that shows a landlord or lender only the fact they asked for, like a balance of at least R20,000. Never the amount, never your transactions.</p>
    <div class="ctas">
      <a class="btn primary" href="tel:""" + DEMO_NUMBER_TEL + """">Call the demo line</a>
      <a class="btn line" href="/wallet">Open your wallet</a>
    </div>
    <p class="note">Demo line <b>""" + DEMO_NUMBER_DISPLAY + """</b>. It runs on Investec Open API <b>sandbox</b> data, so no real accounts are touched.</p>
  </div>

  <div class="stage" id="stage" aria-label="Example call: a caller asks for proof of balance and receives a credential">
    <div class="callbar"><span class="livedot">On a call</span><b>Banking assistant</b><span class="timer" id="timer">00:00</span></div>
    <div class="turns" id="turns">
      <div class="turn you" data-at="400"><small>You</small>Hi, I'm applying for a flat. Can you prove my balance is over R20,000?</div>
      <div class="turn bot" data-at="2200"><small>Assistant</small>Sure. I'll check your account and issue a credential with just that fact.</div>
      <div class="working" data-at="3600" aria-hidden="true"><span></span><span></span><span></span>Checking the account and signing</div>
      <div class="turn bot" data-at="5200"><small>Assistant</small>Done. Open your wallet and enter code <span style="white-space:nowrap">3 6 H J G E</span>.</div>
    </div>
    <div class="vc" id="vc" data-at="6000">
      <div class="vchead"><div><b>Financial claims</b><div style="font-size:.85rem;opacity:.8">Bank-attested credential</div></div><span class="chip" aria-hidden="true"></span></div>
      <ul class="claims">
        <li><span class="tick" aria-hidden="true"><svg width="12" height="12" viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7" stroke="#fff" stroke-width="3.6" fill="none" stroke-linecap="round"/></svg></span>Available balance of at least R20,000</li>
        <li><span class="tick" aria-hidden="true"><svg width="12" height="12" viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7" stroke="#fff" stroke-width="3.6" fill="none" stroke-linecap="round"/></svg></span>No overdraft in the period</li>
      </ul>
      <div class="vcfoot"><span>Issued during your call<br>Signed by the issuer's key</span><span class="code">36H-JGE</span></div>
    </div>
    <button class="replay" id="replay" type="button">Replay the call</button>
  </div>
</div></section>

<section class="contrast" aria-labelledby="c-h"><div class="wrap">
  <h2 id="c-h">A landlord needs one fact. Today they get your whole financial life.</h2>
  <div class="cgrid">
    <div>
      <h3>What you send today</h3>
      <div class="statement" aria-label="Example bank statement">
        <div class="who"><span>Ms N. Dlamini</span><span>Acc ending 4471</span></div>
        <table>
          <tr><th>Date</th><th>Description</th><th>Amount</th></tr>
          <tr><td>02 Dec</td><td>Salary, Acme Holdings</td><td>+38,200.00</td></tr>
          <tr><td>03 Dec</td><td>Medical aid debit order</td><td>−3,140.00</td></tr>
          <tr><td>05 Dec</td><td>Pharmacy, Rosebank</td><td>−612.40</td></tr>
          <tr><td>06 Dec</td><td>Transfer to M. Dlamini</td><td>−2,500.00</td></tr>
          <tr><td>08 Dec</td><td>Clinic consultation</td><td>−850.00</td></tr>
          <tr><td>09 Dec</td><td>Online betting deposit</td><td>−300.00</td></tr>
        </table>
      </div>
      <p class="exposed">Three months of this, emailed to a stranger: your employer, your health, your family, your habits.</p>
    </div>
    <div>
      <h3>What you share with Tshepo</h3>
      <div class="oneline">
        <div class="fact"><span class="seal" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24"><path d="M5 12.5l4.2 4.2L19 7" stroke="#fff" stroke-width="3.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></span>Available balance of at least R20,000</div>
        <p>Signed by the issuer, checked in seconds, and revealing nothing else. You can hold several claims and choose which ones each verifier sees.</p>
      </div>
      <p class="kept">The verifier can't see your balance, your transactions, or even how many other claims you chose not to share.</p>
    </div>
  </div>
</div></section>

<section id="how" aria-labelledby="h-h"><div class="wrap">
  <h2 id="h-h">From phone call to proof in about a minute</h2>
  <ol class="steps">
    <li><h3>Call the assistant</h3><p>Talk to it like a person. It answers balance questions and handles the routine stuff on the spot.</p></li>
    <li><h3>Ask for proof</h3><p>Say what you need to prove and for whom. The assistant checks your account against that threshold.</p><span class="say">"Prove I earn more than R30,000 a month, it's for a car loan."</span></li>
    <li><h3>Get your credential</h3><p>It's signed and saved to your wallet, linked to the call it came from. The assistant reads you a short code too.</p></li>
    <li><h3>Share what you choose</h3><p>Pick the claims to reveal and send a link or QR code. The verifier sees a valid or invalid result, nothing more.</p></li>
  </ol>
</div></section>

<section aria-labelledby="p-h" style="padding-top:0"><div class="wrap provegrid">
  <div>
    <h2 id="p-h">What you can prove</h2>
    <p class="sub" style="margin-top:20px">Every claim is a yes-or-no check against a threshold you set. If your account doesn't meet it, no credential is issued for that claim, and the assistant tells you so.</p>
  </div>
  <ul class="prove">
    <li><b>Available balance</b><span>Your balance today is at or above an amount.</span><em>Rental deposits</em></li>
    <li><b>Monthly inflow</b><span>Average money coming in each month is at or above an amount.</span><em>Leases and loans</em></li>
    <li><b>Steady salary</b><span>A salary-sized credit landed in each of the last few months.</span><em>Employment checks</em></li>
    <li><b>No overdraft</b><span>Your account didn't go negative in the period.</span><em>Credit applications</em></li>
  </ul>
</div></section>

<section class="privacy" id="privacy" aria-labelledby="pr-h"><div class="wrap">
  <h2 id="pr-h">Private by construction, not by promise</h2>
  <p class="sub" style="margin-top:20px">These are properties of how the system is built, so they hold even when nobody is watching.</p>
  <div class="pgrid">
    <div><h3>Thresholds, not amounts</h3><p>A credential says "at least R20,000". The real figure never leaves the bank-side check.</p></div>
    <div><h3>Transactions are discarded</h3><p>Claims are worked out in memory and the raw transactions are dropped straight after. Nothing is stored.</p></div>
    <div><h3>Selective disclosure</h3><p>Built on SD-JWT. Hidden claims are removed cryptographically, so a verifier can't even count them.</p></div>
    <div><h3>Keys stay in hardware</h3><p>Credentials are signed by a key held in AWS KMS. The signing key never touches application code.</p></div>
    <div><h3>Calls stay yours</h3><p>Your call history sits behind your PIN, stores only the last four digits of your number, and expires after seven days.</p></div>
    <div><h3>Read-only, always</h3><p>The assistant can't move money. Payments, advice and anything suspicious go straight to a human banker.</p></div>
  </div>
</div></section>

<section id="verifiers" aria-labelledby="v-h"><div class="wrap vgrid">
  <div>
    <h2 id="v-h">For landlords, lenders and anyone who needs to check</h2>
    <ul>
      <li>Open the link or scan the QR code you were given.</li>
      <li>See valid or invalid, the claims shared with you, and when they expire.</li>
      <li>Check the signature yourself against the issuer's public key.</li>
    </ul>
    <div class="ctas" style="margin-top:0">
      <a class="btn line" href="/verify">Check a credential</a>
      <a class="btn line" href="/.well-known/did.json">See the issuer's DID</a>
    </div>
  </div>
  <div>
<pre aria-label="Example verification request"><span class="c"># Verify a presentation over the API</span>
<span class="k">curl</span> -X POST <span class="s">https://&lt;wallet-host&gt;/api/verify</span> \\
  -H <span class="s">'Content-Type: application/json'</span> \\
  -d <span class="s">'{"token": "eyJhbGciOiJFUzI1NiIs...~WyJ...~"}'</span>

<span class="c"># Response</span>
{
  <span class="s">"valid"</span>: true,
  <span class="s">"issued_via"</span>: <span class="s">"Amazon Connect"</span>,
  <span class="s">"disclosed_claims"</span>: [
    { <span class="s">"type"</span>: <span class="s">"BALANCE"</span>, <span class="s">"operator"</span>: <span class="s">"GTE"</span>,
      <span class="s">"threshold"</span>: 20000, <span class="s">"currency"</span>: <span class="s">"ZAR"</span>, <span class="s">"met"</span>: true }
  ]
}</pre>
  </div>
</div></section>

<section class="arch" aria-labelledby="a-h"><div class="wrap">
  <h2 id="a-h">What happens behind the call</h2>
  <div class="flow" role="list">
    <div class="node" role="listitem"><b>Amazon Connect</b><span>Answers the call and passes it to the assistant</span></div>
    <div class="join" aria-hidden="true">›</div>
    <div class="node" role="listitem"><b>Lex + Bedrock</b><span>Understands you and decides what to do next</span></div>
    <div class="join" aria-hidden="true">›</div>
    <div class="node key" role="listitem"><b>AgentCore Gateway</b><span>Gives the assistant its tools over MCP</span></div>
    <div class="join" aria-hidden="true">›</div>
    <div class="node" role="listitem"><b>Bank data</b><span>Read-only Investec Open API, sandbox</span></div>
    <div class="join" aria-hidden="true">›</div>
    <div class="node" role="listitem"><b>Issuer + KMS</b><span>Checks the claim and signs the SD-JWT</span></div>
    <div class="join" aria-hidden="true">›</div>
    <div class="node" role="listitem"><b>Your wallet</b><span>Shows the call, the credential and what to share</span></div>
  </div>
  <p class="archnote">Everything runs serverless on AWS in London and is defined in one CloudFormation stack. The assistant only gets two tools: a read-only account snapshot and the credential issuer. It can't do anything else.</p>
</div></section>

<section aria-labelledby="t-h"><div class="wrap">
  <div class="trybox">
    <div>
      <h2 id="t-h">Try it in the next two minutes</h2>
      <ol>
        <li>Call the demo line and say your reference is DEMO-1042.</li>
        <li>Ask: "Can you prove my balance is over R20,000?"</li>
        <li>Open your wallet and enter the code the assistant reads out.</li>
        <li>Share one claim and open the link as a verifier would.</li>
      </ol>
    </div>
    <div>
      <a class="num" href="tel:""" + DEMO_NUMBER_TEL + """">""" + DEMO_NUMBER_DISPLAY + """</a>
      <div class="ctas" style="margin-top:0">
        <a class="btn light" href="tel:""" + DEMO_NUMBER_TEL + """">Call the demo line</a>
        <a class="btn ghost" href="/wallet">Open your wallet</a>
      </div>
      <small>Standard call rates to a US number apply. All data is sandbox mock data.</small>
    </div>
  </div>
</div></section>
</main>

<footer><div class="wrap fgrid">
  <p><b style="color:var(--ink)">Tshepo</b> means trust and hope in Sesotho and Setswana. This is a hackathon demo built on the Investec Open API sandbox. It isn't an Investec product and isn't affiliated with or endorsed by Investec. Credentials issued here are for demonstration only and say so inside the credential.</p>
  <nav aria-label="Footer"><a href="/wallet">Wallet</a><a href="/verify">Verify</a><a href="/.well-known/jwks.json">Issuer keys</a></nav>
</div></footer>

<script>
(function(){
  var nav=document.getElementById("nav");
  addEventListener("scroll",function(){nav.classList.toggle("scrolled",scrollY>8)},{passive:true});

  var stage=document.getElementById("stage"),items=[].slice.call(stage.querySelectorAll("[data-at]"));
  var timerEl=document.getElementById("timer"),timers=[],tick=null,still=matchMedia("(prefers-reduced-motion: reduce)").matches;
  function clear(){timers.forEach(clearTimeout);timers=[];clearInterval(tick);items.forEach(function(el){el.classList.remove("on")})}
  function play(){
    clear();
    if(still){items.forEach(function(el){if(!el.classList.contains("working"))el.classList.add("on")});timerEl.textContent="01:12";return}
    var start=Date.now();timerEl.textContent="00:00";
    tick=setInterval(function(){var s=Math.floor((Date.now()-start)/1000)+58;timerEl.textContent=String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0")},1000);
    items.forEach(function(el){
      timers.push(setTimeout(function(){el.classList.add("on")},+el.dataset.at));
      if(el.classList.contains("working"))timers.push(setTimeout(function(){el.classList.remove("on")},5000));
    });
    timers.push(setTimeout(function(){clearInterval(tick)},6500));
  }
  document.getElementById("replay").addEventListener("click",play);
  if("IntersectionObserver" in window){
    var seen=false;new IntersectionObserver(function(e){if(e[0].isIntersecting&&!seen){seen=true;play()}},{threshold:.35}).observe(stage);
  }else{play()}
})();
</script>
</body>
</html>"""
