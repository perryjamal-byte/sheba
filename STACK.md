# SHEBA — Autonomous AI Agent Stack
### Built by Jamal Perry · Spaid Enterprise INC
> An open blueprint for a fully autonomous personal AI agent with live trading,
> local-first communication, 3D creation, and zero monthly AI cost.

---

## What This Is

Sheba is a self-hosted autonomous agent that runs 24/7 on a Mac.
She trades crypto, manages your calendar, searches the web, creates 3D content,
and talks to you through your phone — all without you touching a keyboard.

**Cost to run: $0/month** (uses free AI tiers)

---

## Full Tech Stack

```
┌─────────────────────────────────────────────────────────────┐
│                        YOUR PHONE                           │
│              http://<tailscale-ip>:8080                     │
└───────────────────────────┬─────────────────────────────────┘
                            │ Tailscale (encrypted tunnel)
┌───────────────────────────▼─────────────────────────────────┐
│                     YOUR MAC (always on)                    │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              WEB UI  (Flask · port 8080)            │   │
│  │         Phone-friendly chat interface               │   │
│  └────────────────────────┬────────────────────────────┘   │
│                           │                                 │
│  ┌────────────────────────▼────────────────────────────┐   │
│  │                  SHEBA AGENT CORE                   │   │
│  │            sheba_agent.py  (Python 3.13)            │   │
│  │                                                     │   │
│  │  AI Brain (priority order — all free):              │   │
│  │    1. NVIDIA NIM  → Llama 3.3 70B  (primary)       │   │
│  │    2. Groq        → Llama 3.3 70B  (fallback)      │   │
│  │    3. Ollama      → llama3.2       (offline)        │   │
│  │    4. Claude      → Sonnet         (optional/paid)  │   │
│  └──────┬──────────────────────────────────────────────┘   │
│         │                                                   │
│  ┌──────▼──────────────────────────────────────────────┐   │
│  │                   TOOL LAYER                        │   │
│  │                                                     │   │
│  │  Built-in Tools:          MCP Servers:              │   │
│  │  • get_crypto_price       • brave-search            │   │
│  │  • get_portfolio          • filesystem              │   │
│  │  • get_market_sentiment   • memory (graph)          │   │
│  │  • run_shell_command      • github                  │   │
│  │  • get_weather            • blender                 │   │
│  │  • save_note/get_notes    • ffmpeg                  │   │
│  │  • movie project          • sequential-thinking     │   │
│  └──────┬──────────────────────────────────────────────┘   │
│         │                                                   │
│  ┌──────▼──────────────────────────────────────────────┐   │
│  │              EXTERNAL INTEGRATIONS                  │   │
│  │  • Coinbase Advanced Trade (ccxt · CDP keys)        │   │
│  │  • CoinGecko API (prices · free)                    │   │
│  │  • Fear & Greed Index (alternative.me · free)       │   │
│  │  • iCloud Calendar (CalDAV · free)                  │   │
│  │  • Brave Search API                                 │   │
│  │  • Blender (3D via MCP addon)                       │   │
│  │  • GitHub                                           │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                 DATA / MEMORY                       │   │
│  │  • ChromaDB  — vector memory (data/brain/)          │   │
│  │  • JSONL     — trade journal, notes, logs           │   │
│  │  • JSON      — configs, user profile, rules         │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              SYSTEM / INFRA                         │   │
│  │  • macOS LaunchAgents (always-on, auto-restart)     │   │
│  │  • Tailscale (remote access · free tier)            │   │
│  │  • Local Web UI (real-time alerts via SSE)           │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

---

## Layer-by-Layer Breakdown

### 1. AI Brain — Free Stack
| Provider | Model | Cost | Use |
|----------|-------|------|-----|
| NVIDIA NIM | Llama 3.3 70B | Free | Primary — best free option |
| Groq | Llama 3.3 70B | Free tier | Fallback if NIM is slow |
| Ollama | llama3.2 (local) | Free | Offline, no internet needed |
| Claude Sonnet | claude-sonnet | Paid | Optional upgrade |

Sign up: [build.nvidia.com](https://build.nvidia.com) · [groq.com](https://groq.com) · [ollama.ai](https://ollama.ai)

---

### 2. Communication — Local First
| Channel | How | Cost |
|---------|-----|------|
| Web UI | Flask on port 8080 | Free |
| Remote access | Tailscale (VPN) | Free tier |
| Push alerts | Local web UI (SSE) | Free — no third party |
| iMessage | imsg CLI binary | Free (Mac only) |

Your data never leaves your network. Tailscale encrypts everything end-to-end.

---

### 3. Trading Engine
| Component | Tech | Notes |
|-----------|------|-------|
| Exchange | Coinbase Advanced Trade | CDP/EC key auth |
| Library | ccxt | Unified exchange API |
| Strategy | Volume Profile | VAH/VAL/POC breakouts |
| Signal | Breakout/Breakdown | Min 1.5:1 risk/reward |
| Execution | Auto (live mode) | 4% account risk per trade |
| Prices | CoinGecko API | Free, no key needed |
| Sentiment | Fear & Greed Index | alternative.me, free |

**Symbols traded:** BTC · ETH · SOL · XRP · DOGE · SUI · ADA · HYPE · TAO (perps) + XLM (spot)

---

### 4. MCP Servers (Tool Extensions)
MCP = Model Context Protocol. Pluggable tool servers the AI uses like hands.

| Server | What It Does | Install |
|--------|-------------|---------|
| brave-search | Real-time web search | `npx @modelcontextprotocol/server-brave-search` |
| filesystem | Read/write local files | `npx @modelcontextprotocol/server-filesystem` |
| memory | Persistent knowledge graph | `npx @modelcontextprotocol/server-memory` |
| github | Repos, issues, PRs | `npx @modelcontextprotocol/server-github` |
| blender | 3D scene creation | `uvx blender-mcp` |
| ffmpeg | Video editing/rendering | `npx ffmpeg-mcp` |
| sequential-thinking | Multi-step planning | `npx @modelcontextprotocol/server-sequential-thinking` |

---

### 5. Data Storage
```
data/
├── brain/          ← ChromaDB vector embeddings (long-term memory)
├── logs/           ← Agent activity logs (JSONL)
├── journal/
│   └── paper_trades.jsonl   ← Trade signal history
├── memory/         ← JSONL flat memory store
└── notes.jsonl     ← Saved notes

configs/
├── sheba_rules.json          ← Agent behavior rules
├── auto_config.json          ← Auto-trading config
└── user_profile.json         ← Who Jamal is (context for AI)

workspace/watchlists/
├── trade_plan_rules.json     ← Entry/exit strategy rules
└── trade_engine_settings.json ← Risk/reward thresholds
```

---

### 6. Infrastructure
```
macOS LaunchAgents (auto-start on boot, auto-restart on crash):
  com.sheba.runner   → runs sheba_agent.py (the agent)
  com.sheba.gateway  → OpenClaw AI gateway

Tailscale:
  Install on Mac + iPhone
  Your Mac gets a stable private IP (100.x.x.x)
  Access Sheba from anywhere at http://100.x.x.x:8080
```

---

## How to Build Your Own Version

### Minimum Requirements
- Mac (M1/M2/M3 recommended, Intel works)
- Python 3.11+
- Homebrew

### Step 1 — Clone / copy this structure
```
your-agent/
├── app/
│   ├── agent.py        ← brain (copy sheba_agent.py, rename)
│   └── web.py          ← web UI (copy sheba_web.py)
├── data/               ← auto-created
├── configs/
│   └── rules.json
├── .env                ← your keys
└── run.sh              ← startup script
```

### Step 2 — Get free AI keys
```bash
# NVIDIA NIM (free — best quality)
# Sign up at build.nvidia.com → API Keys → Generate

# Groq (free tier — fast)
# Sign up at groq.com → API Keys

# Ollama (local — no internet)
brew install ollama
ollama pull llama3.2
```

### Step 3 — .env file
```env
NVIDIA_NIM_KEY=nvapi-...
GROQ_API_KEY=gsk_...
TELEGRAM_BOT_TOKEN=...    # optional alerts
COINBASE_API_KEY=...      # if trading
COINBASE_API_SECRET=...
BRAVE_API_KEY=...         # if web search
```

### Step 4 — Install dependencies
```bash
pip install openai anthropic ccxt flask mcp python-dotenv
brew install tailscale
```

### Step 5 — Set up Tailscale
```bash
brew install tailscale
# Sign up at tailscale.com (free)
# Install Tailscale on your iPhone too
# Your Mac gets a stable 100.x.x.x address
```

### Step 6 — Run it
```bash
python3 app/agent.py
# Then open http://10.0.0.75:8080 on your phone (home WiFi)
# Or http://100.x.x.x:8080 anywhere via Tailscale
```

### Step 7 — Make it always-on (LaunchAgent)
```xml
<!-- ~/Library/LaunchAgents/com.youragent.runner.plist -->
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.youragent.runner</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/zsh</string>
    <string>/path/to/your/run.sh</string>
  </array>
  <key>KeepAlive</key><true/>
  <key>RunAtLoad</key><true/>
</dict>
</plist>
```
```bash
launchctl load ~/Library/LaunchAgents/com.youragent.runner.plist
```

---

## What Makes This Different

| Feature | This Stack | Typical Chatbot |
|---------|-----------|-----------------|
| Always running | Yes (LaunchAgent) | No |
| Costs $0/month | Yes (free AI tiers) | Usually paid API |
| Local-first | Yes (no cloud dependency) | Cloud only |
| Executes real trades | Yes (Coinbase) | No |
| Extends via MCP | Yes (plug in any tool) | No |
| Your phone access | Yes (Tailscale) | No |
| Offline fallback | Yes (Ollama) | No |

---

## What's Coming Next (Roadmap)

- [ ] WebSocket price feed (real-time vs 30min polling)
- [ ] Live trade execution engine
- [ ] Real-time trade alerts to local web UI only (no third parties)
- [ ] LunarCrush sentiment layer
- [ ] Portfolio performance dashboard in web UI
- [ ] Multi-agent support (spawn specialist agents)

---

## Credits

Built by **Jamal Perry** — Spaid Enterprise INC
Purpose: Fund more agents for humanity.

Stack assembled with Claude Code + NVIDIA NIM + the belief that
powerful AI tools shouldn't cost a fortune.
