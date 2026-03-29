# SHEBA — Autonomous AI Agent
### Built by Jamal Perry · Spaid Enterprise INC

> A fully autonomous personal AI agent that runs 24/7 on your Mac.
> Trades crypto, manages your calendar, searches the web, creates 3D content,
> and talks to you through your phone — **at $0/month**.

---

## What Sheba Does

- **Trades crypto automatically** — Coinbase perps, Volume Profile strategy, auto-executes
- **Talks to you on your phone** — web UI accessible from anywhere via Tailscale
- **Manages your calendar** — reads/writes iCloud Calendar directly
- **Searches the web** — real-time news, market data, research
- **Creates 3D content** — controls Blender autonomously via MCP
- **Remembers everything** — vector memory + JSONL journal
- **Never stops** — macOS LaunchAgent auto-restarts on crash or reboot

## Cost

| Component | Cost |
|-----------|------|
| NVIDIA NIM (primary AI brain) | Free |
| Groq (fallback AI) | Free |
| Ollama (local offline AI) | Free |
| Tailscale (remote phone access) | Free |
| Trade alerts (local web UI) | Free |
| Coinbase API | Free |
| **Total** | **$0/month** |

---

## Quick Start

### 1. Requirements
- Mac (M1/M2/M3 or Intel)
- Python 3.11+
- Homebrew

### 2. Clone
```bash
git clone https://github.com/spaid-enterprise/sheba.git
cd sheba
```

### 3. Get your free AI keys
| Provider | Link | Notes |
|----------|------|-------|
| NVIDIA NIM | [build.nvidia.com](https://build.nvidia.com) | Free, best quality |
| Groq | [groq.com](https://groq.com) | Free tier, very fast |
| Ollama | [ollama.ai](https://ollama.ai) | Local, no internet needed |

### 4. Configure
```bash
cp .env.example .env
# Edit .env with your keys
nano .env
```

### 5. Install dependencies
```bash
pip install openai anthropic ccxt flask mcp python-dotenv chromadb
brew install ollama tailscale
ollama pull llama3.2
```

### 6. Set up Tailscale (phone access from anywhere)
```bash
brew install tailscale
# Sign up at tailscale.com (free)
# Install Tailscale on your iPhone too
```

### 7. Run
```bash
python3 app/sheba_agent.py
```

Open **http://10.0.0.75:8080** on your phone (home WiFi)
or **http://100.x.x.x:8080** from anywhere via Tailscale

### 8. Make it always-on (auto-start on boot)
```bash
# Edit the plist with your paths
cp configs/com.sheba.runner.plist.example ~/Library/LaunchAgents/com.sheba.runner.plist
launchctl load ~/Library/LaunchAgents/com.sheba.runner.plist
```

---

## Trading Setup

Sheba uses **Coinbase Advanced Trade** with a Volume Profile strategy.

**Strategy:** VAH/VAL/POC breakouts — waits for price to break key levels,
enters with confirmation, 1.5:1 minimum risk/reward.

**Symbols:** BTC · ETH · SOL · XRP · DOGE · SUI · ADA · HYPE · TAO (perps)

**Risk:** 4% of account per trade (configurable in `configs/auto_config.json`)

To enable live trading:
1. Create a Coinbase Advanced Trade API key (CDP format, not legacy HMAC)
2. Add keys to `.env`
3. Set `"auto_mode": true` in `configs/auto_config.json`

---

## Architecture

See **[STACK.md](STACK.md)** for the complete technical breakdown,
layer-by-layer explanation, and instructions for building your own version.

---

## MCP Servers (Pluggable Tools)

Sheba uses the [Model Context Protocol](https://modelcontextprotocol.io) to extend
her capabilities. Add any MCP server to give her new tools without rewriting code.

| Server | Purpose |
|--------|---------|
| brave-search | Real-time web search |
| filesystem | Read/write local files |
| memory | Persistent knowledge graph |
| github | Repos, issues, PRs |
| blender | 3D scene creation |
| ffmpeg | Video editing/rendering |
| sequential-thinking | Multi-step planning |

---

## Roadmap

- [x] Web UI (phone-friendly, Tailscale remote access)
- [x] Free AI stack (NIM → Groq → Ollama fallback chain)
- [x] Coinbase trading (Volume Profile strategy, paper mode)
- [x] iCloud Calendar read/write
- [x] Morning briefing (weather, BTC price, sentiment)
- [x] Blender MCP (3D content creation)
- [ ] WebSocket real-time price feed (replace polling)
- [ ] Live trade execution engine
- [ ] Real-time trade alerts in local web UI (no third parties)
- [ ] LunarCrush sentiment as signal layer
- [ ] Portfolio performance dashboard
- [ ] Multi-agent spawning

---

## Built By

**Jamal Perry** — [Spaid Enterprise INC](https://github.com/spaid-enterprise)

Built with Claude Code · NVIDIA NIM · and the belief that
powerful AI tools shouldn't cost a fortune.

*"Fund more agents for humanity."*
