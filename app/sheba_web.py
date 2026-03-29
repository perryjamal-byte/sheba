"""
sheba_web.py — Web UI communication layer for Sheba.
Replaces iMessage entirely. Phone-friendly chat interface on port 8080.

Access from iPhone (home WiFi): http://10.0.0.75:8080
Access from anywhere:           Install Tailscale on Mac + iPhone → same URL works anywhere
"""

import time, threading, logging, queue
from flask import Flask, request, jsonify

log = logging.getLogger("sheba.web")

PORT = 8080

# ── shared state ──────────────────────────────────────────────────────────────
_inbox: queue.Queue = None          # set by start_web_server — messages IN from user
_outbox: list       = []            # messages OUT from Sheba to browser
_outbox_lock        = threading.Lock()
_trades: list       = []            # live trade cards
_trades_lock        = threading.Lock()

# ── Flask app ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.logger.disabled = True
import logging as _lg
_lg.getLogger("werkzeug").setLevel(_lg.ERROR)   # silence Flask request logs


HTML = r"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="theme-color" content="#000000">
  <title>SHEBA 007</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
    html, body { height: 100%; background: #000; color: #fff; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    body { display: flex; flex-direction: column; height: 100dvh; }

    /* ── Tabs ── */
    #tabs { display: flex; background: #1c1c1e; border-bottom: 1px solid #2c2c2e; flex-shrink: 0; }
    .tab { flex: 1; padding: 10px; text-align: center; font-size: 13px; font-weight: 600;
           color: #8e8e93; cursor: pointer; border-bottom: 2px solid transparent; }
    .tab.active { color: #fff; border-bottom: 2px solid #0a84ff; }

    /* ── Trade panel ── */
    #trade-panel { flex: 1; overflow-y: auto; padding: 12px; display: none; flex-direction: column; gap: 10px; }
    #trade-panel.visible { display: flex; }
    .trade-card {
      background: #1c1c1e; border-radius: 14px; padding: 14px 16px;
      border-left: 4px solid #30d158;
    }
    .trade-card.short { border-left-color: #ff453a; }
    .trade-card .tc-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .trade-card .tc-sym { font-size: 17px; font-weight: 700; }
    .trade-card .tc-side { font-size: 12px; font-weight: 600; padding: 3px 8px; border-radius: 8px; }
    .tc-side.long  { background: #1a3a1a; color: #30d158; }
    .tc-side.short { background: #3a1a1a; color: #ff453a; }
    .trade-card .tc-row { display: flex; justify-content: space-between; font-size: 13px;
                          color: #ebebf5cc; padding: 2px 0; }
    .trade-card .tc-row span:last-child { font-weight: 500; color: #fff; }
    .trade-card .tc-status { margin-top: 8px; font-size: 11px; color: #8e8e93; }
    .no-trades { color: #636366; text-align: center; margin-top: 40px; font-size: 14px; }

    #header {
      background: #1c1c1e;
      padding: 14px 16px 10px;
      text-align: center;
      border-bottom: 1px solid #2c2c2e;
      flex-shrink: 0;
    }
    #header h1 { font-size: 17px; font-weight: 600; letter-spacing: 0.5px; }
    #header .sub { font-size: 12px; color: #8e8e93; margin-top: 2px; }
    .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: #30d158; margin-right: 5px; vertical-align: middle; }

    #chat {
      flex: 1;
      overflow-y: auto;
      padding: 16px 12px;
      display: flex;
      flex-direction: column;
      gap: 6px;
      -webkit-overflow-scrolling: touch;
    }

    .bubble-wrap { display: flex; flex-direction: column; }
    .bubble-wrap.user { align-items: flex-end; }
    .bubble-wrap.sheba { align-items: flex-start; }

    .bubble {
      max-width: 78%;
      padding: 9px 14px;
      border-radius: 18px;
      font-size: 15px;
      line-height: 1.45;
      word-wrap: break-word;
      white-space: pre-wrap;
    }
    .bubble.user  { background: #0a84ff; color: #fff; border-bottom-right-radius: 5px; }
    .bubble.sheba { background: #1c1c1e; color: #fff; border-bottom-left-radius: 5px; }

    .ts { font-size: 11px; color: #6e6e73; margin-top: 3px; padding: 0 4px; }

    #typing {
      align-self: flex-start;
      color: #8e8e93;
      font-size: 13px;
      padding: 2px 4px;
      display: none;
      margin-left: 4px;
    }

    #input-bar {
      background: #1c1c1e;
      border-top: 1px solid #2c2c2e;
      padding: 8px 10px;
      padding-bottom: max(8px, env(safe-area-inset-bottom));
      display: flex;
      gap: 8px;
      align-items: flex-end;
      flex-shrink: 0;
    }
    #msg {
      flex: 1;
      background: #2c2c2e;
      color: #fff;
      border: none;
      border-radius: 20px;
      padding: 9px 14px;
      font-size: 16px;
      resize: none;
      outline: none;
      max-height: 120px;
      font-family: inherit;
      line-height: 1.4;
      overflow-y: auto;
    }
    #msg::placeholder { color: #636366; }
    #send-btn {
      background: #0a84ff;
      border: none;
      border-radius: 50%;
      width: 36px;
      height: 36px;
      min-width: 36px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      flex-shrink: 0;
      margin-bottom: 1px;
      transition: background 0.15s;
    }
    #send-btn:disabled { background: #3a3a3c; cursor: default; }
    #send-btn svg { width: 16px; height: 16px; fill: white; }
  </style>
</head>
<body>
  <div id="header">
    <h1><span class="dot"></span>SHEBA 007</h1>
    <div class="sub">Autonomous Agent — Always On</div>
  </div>

  <div id="tabs">
    <div class="tab active" onclick="switchTab('chat')">CHAT</div>
    <div class="tab" onclick="switchTab('trades')" id="tab-trades">TRADES</div>
  </div>

  <div id="chat"></div>
  <div id="trade-panel"></div>
  <div id="typing">Sheba is thinking…</div>

  <div id="input-bar">
    <textarea id="msg" placeholder="Message Sheba…" rows="1"></textarea>
    <button id="send-btn" onclick="sendMsg()">
      <svg viewBox="0 0 24 24"><path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z"/></svg>
    </button>
  </div>

  <script>
    var lastTs = 0;
    var waiting = false;

    function fmt(ts) {
      var d = new Date(ts * 1000);
      return d.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
    }

    function addMsg(text, role, ts) {
      var chat = document.getElementById('chat');
      var wrap = document.createElement('div');
      wrap.className = 'bubble-wrap ' + role;
      var bub = document.createElement('div');
      bub.className = 'bubble ' + role;
      bub.textContent = text;
      var stamp = document.createElement('div');
      stamp.className = 'ts';
      stamp.textContent = fmt(ts);
      wrap.appendChild(bub);
      wrap.appendChild(stamp);
      chat.appendChild(wrap);
      chat.scrollTop = chat.scrollHeight;
    }

    function sendMsg() {
      var ta = document.getElementById('msg');
      var text = ta.value.trim();
      if (!text || waiting) return;
      ta.value = '';
      ta.style.height = '';
      addMsg(text, 'user', Date.now() / 1000);
      waiting = true;
      document.getElementById('send-btn').disabled = true;
      document.getElementById('typing').style.display = 'block';
      document.getElementById('chat').scrollTop = document.getElementById('chat').scrollHeight;

      fetch('/send', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({message: text})
      }).catch(function() {
        addMsg('Connection error — check that Sheba is running.', 'sheba', Date.now()/1000);
        waiting = false;
        document.getElementById('send-btn').disabled = false;
        document.getElementById('typing').style.display = 'none';
      });
    }

    function poll() {
      fetch('/poll?since=' + lastTs)
        .then(function(r) { return r.json(); })
        .then(function(msgs) {
          if (msgs.length > 0) {
            document.getElementById('typing').style.display = 'none';
            document.getElementById('send-btn').disabled = false;
            waiting = false;
          }
          msgs.forEach(function(m) {
            addMsg(m.text, m.from, m.ts);
            if (m.ts > lastTs) lastTs = m.ts;
          });
        })
        .catch(function() {})
        .finally(function() {
          setTimeout(poll, 2000);
        });
    }

    document.getElementById('msg').addEventListener('keydown', function(e) {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMsg();
      }
    });

    document.getElementById('msg').addEventListener('input', function() {
      this.style.height = '';
      this.style.height = Math.min(this.scrollHeight, 120) + 'px';
    });

    // ── Tab switching ─────────────────────────────────────────────────────────
    var currentTab = 'chat';
    function switchTab(tab) {
      currentTab = tab;
      document.querySelectorAll('.tab').forEach(function(t) { t.classList.remove('active'); });
      document.querySelector('[onclick="switchTab(\'' + tab + '\')"]').classList.add('active');
      document.getElementById('chat').style.display       = tab === 'chat'   ? 'flex' : 'none';
      document.getElementById('trade-panel').style.display = tab === 'trades' ? 'flex' : 'none';
      document.getElementById('input-bar').style.display  = tab === 'chat'   ? 'flex' : 'none';
      if (tab === 'trades') {
        document.getElementById('tab-trades').style.color = '#fff';
        pollTrades();
      }
    }

    // ── Trade cards ───────────────────────────────────────────────────────────
    var lastTradeTs = 0;
    function renderTrade(t) {
      var panel = document.getElementById('trade-panel');
      var no    = panel.querySelector('.no-trades');
      if (no) no.remove();
      var card  = document.createElement('div');
      var side  = (t.side || '').toLowerCase();
      card.className = 'trade-card ' + side;
      var ts = t.ts ? new Date(t.ts).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'}) : '';
      card.innerHTML =
        '<div class="tc-header">' +
          '<span class="tc-sym">' + (t.symbol||'') + '</span>' +
          '<span class="tc-side ' + side + '">' + side.toUpperCase() + '</span>' +
        '</div>' +
        '<div class="tc-row"><span>Entry</span><span>$' + Number(t.entry||0).toLocaleString() + '</span></div>' +
        '<div class="tc-row"><span>Stop</span><span>$' + Number(t.stop||0).toLocaleString() + '</span></div>' +
        '<div class="tc-row"><span>Target 1</span><span>$' + Number(t.target_1||0).toLocaleString() + '</span></div>' +
        '<div class="tc-row"><span>Target 2</span><span>$' + Number(t.target_2||0).toLocaleString() + '</span></div>' +
        '<div class="tc-row"><span>R:R</span><span>' + (t.rr||'—') + ':1</span></div>' +
        '<div class="tc-status">' + (t.status||'') + ' · ' + ts + '</div>';
      panel.insertBefore(card, panel.firstChild);
    }

    function pollTrades() {
      fetch('/trades?since=' + lastTradeTs)
        .then(function(r) { return r.json(); })
        .then(function(trades) {
          trades.forEach(function(t) {
            renderTrade(t);
            if (t.ts_num && t.ts_num > lastTradeTs) lastTradeTs = t.ts_num;
          });
          if (currentTab === 'trades') setTimeout(pollTrades, 3000);
        })
        .catch(function() { if (currentTab === 'trades') setTimeout(pollTrades, 5000); });
    }

    // ── Init trade panel ──────────────────────────────────────────────────────
    (function() {
      var panel = document.getElementById('trade-panel');
      panel.style.display = 'none';
      var empty = document.createElement('div');
      empty.className = 'no-trades';
      empty.textContent = 'No trades yet — engine is watching the market';
      panel.appendChild(empty);
    })();

    poll();
  </script>
</body>
</html>"""


@app.route("/")
def index():
    return HTML


@app.route("/send", methods=["POST"])
def receive():
    data = request.get_json(silent=True) or {}
    msg = (data.get("message") or "").strip()
    if msg and _inbox is not None:
        _inbox.put(msg)
        log.info(f"Web in: {msg[:80]}")
    return jsonify({"ok": True})


@app.route("/poll")
def poll():
    since = float(request.args.get("since", 0))
    with _outbox_lock:
        msgs = [m for m in _outbox if m["ts"] > since]
    return jsonify(msgs)


@app.route("/trades")
def trades():
    since = float(request.args.get("since", 0))
    with _trades_lock:
        result = [t for t in _trades if t.get("ts_num", 0) > since]
    return jsonify(result)


@app.route("/health")
def health():
    return jsonify({"status": "ok", "port": PORT})


# ── Public API ─────────────────────────────────────────────────────────────────

def web_trade(trade: dict):
    """Push a trade card to the TRADES tab in the browser UI."""
    ts_num = time.time()
    with _trades_lock:
        _trades.append({**trade, "ts_num": ts_num})
        if len(_trades) > 100:
            _trades.pop(0)
    log.info(f"Trade card: {trade.get('symbol')} {trade.get('side')} {trade.get('status')}")


def web_send(text: str):
    """Called by sheba_007 to push a message to the browser UI."""
    import re
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
    text = re.sub(r'<think>.*',          '', text, flags=re.DOTALL)
    text = text.strip()
    if not text:
        return
    text = text[:3000]
    with _outbox_lock:
        _outbox.append({"ts": time.time(), "text": text, "from": "sheba"})
        # Keep last 200 messages in memory
        if len(_outbox) > 200:
            _outbox.pop(0)
    log.info(f"Web out: {text[:80]}")


def start_web_server(inbox_queue: queue.Queue):
    """Start Flask web server in a background thread. Call once at startup."""
    global _inbox
    _inbox = inbox_queue
    t = threading.Thread(
        target=lambda: app.run(
            host="0.0.0.0",
            port=PORT,
            debug=False,
            use_reloader=False,
            threaded=True,
        ),
        daemon=True,
        name="sheba-web",
    )
    t.start()
    log.info(f"Web UI started → http://10.0.0.75:{PORT}")
