#!/usr/bin/env python3
"""
sheba_agent.py — Jamal's Autonomous Agent
──────────────────────────────────────────
Brain    : NVIDIA NIM — Llama 3.3 70B (FREE, already set up)
           Groq — Llama 3.3 70B (FREE tier fallback)
           Ollama — local free fallback
           Claude — optional, only if API key present
Comms    : Web UI → http://10.0.0.75:8080 (Tailscale: http://100.64.151.40:8080)
Tools    : MCP servers — search, browser, files, memory, github, coinbase
Purpose  : Off-desk work — tasks that leave your desk, not land on it
Cost     : $0/month using NIM + Groq free tiers
"""

import os, sys, json, asyncio, logging, time, threading, queue
from pathlib import Path
from datetime import datetime

# ── env ──────────────────────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
except ImportError:
    pass

# ── paths ─────────────────────────────────────────────────────────────────────
BASE     = Path("/Users/soulospaid/.openclaw/workspace/ops/sheba")
LOG_FILE = BASE / "data" / "logs" / "sheba_agent.log"
LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

# ── logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(levelname)-7s │ %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("sheba")

# ── keys ──────────────────────────────────────────────────────────────────────
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")   # optional — costs money
BRAVE_KEY     = os.getenv("BRAVE_API_KEY", "")
GITHUB_TOKEN  = os.getenv("GITHUB_TOKEN", "")
NIM_KEY       = os.getenv("NVIDIA_NIM_KEY", "")       # free — primary AI
GROQ_KEY      = os.getenv("GROQ_API_KEY", "")         # free tier — fallback
COINBASE_KEY  = os.getenv("COINBASE_API_KEY", "")
COINBASE_SEC  = os.getenv("COINBASE_API_SECRET", "")

# AI model priority — NIM is free and already configured
NIM_MODEL     = "meta/llama-3.3-70b-instruct"
GROQ_MODEL    = "llama-3.3-70b-versatile"
OLLAMA_MODEL  = "llama3.2"
CLAUDE_MODEL  = "claude-sonnet-4-5-20250929"
NIM_BASE_URL  = "https://integrate.api.nvidia.com/v1"

# ── conversation history ───────────────────────────────────────────────────────
_history: list = []   # [{role, content}] — last 10 turns

# ══════════════════════════════════════════════════════════════════════════════
# MCP SERVER DEFINITIONS
# Each entry: name, command, args, env, description
# ══════════════════════════════════════════════════════════════════════════════

def _mcp_servers() -> list[dict]:
    servers = []

    # ── Brave Search ──────────────────────────────────────────────────────────
    if BRAVE_KEY:
        servers.append({
            "name": "brave-search",
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-brave-search"],
            "env": {"BRAVE_API_KEY": BRAVE_KEY},
            "description": "Search the web for real-time information",
        })

    # ── Filesystem ────────────────────────────────────────────────────────────
    servers.append({
        "name": "filesystem",
        "command": "npx",
        "args": [
            "-y", "@modelcontextprotocol/server-filesystem",
            str(Path.home() / "Documents"),
            str(Path.home() / "Desktop"),
            str(Path.home() / "Downloads"),
            str(BASE),
        ],
        "env": {},
        "description": "Read and write files on Jamal's Mac",
    })

    # ── Memory (persistent knowledge graph) ──────────────────────────────────
    memory_path = str(BASE / "data" / "memory_graph.json")
    servers.append({
        "name": "memory",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-memory"],
        "env": {"MEMORY_FILE_PATH": memory_path},
        "description": "Remember facts about Jamal, his goals, preferences, and ongoing work",
    })

    # ── GitHub ────────────────────────────────────────────────────────────────
    if GITHUB_TOKEN:
        servers.append({
            "name": "github",
            "command": "npx",
            "args": ["-y", "@modelcontextprotocol/server-github"],
            "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": GITHUB_TOKEN},
            "description": "Manage GitHub repos, issues, pull requests, and code",
        })

    # ── Blender MCP — 3D scene and animation creation ────────────────────────
    # Requires: Blender running with the blender-mcp addon installed
    # Install addon from: https://github.com/ahujasid/blender-mcp
    import shutil
    _uvx = shutil.which("uvx") or "/opt/homebrew/bin/uvx"
    if Path(_uvx).exists():
        servers.append({
            "name": "blender",
            "command": _uvx,
            "args": ["blender-mcp"],
            "env": {},
            "description": "Create 3D scenes, objects, materials, animations and render movies in Blender",
        })

    # ── FFmpeg MCP — video assembly and editing ───────────────────────────────
    # Requires: ffmpeg installed (brew install ffmpeg)
    _ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    if Path(_ffmpeg).exists():
        servers.append({
            "name": "ffmpeg",
            "command": "npx",
            "args": ["-y", "ffmpeg-mcp"],
            "env": {"FFMPEG_PATH": _ffmpeg},
            "description": "Assemble video files, combine Blender renders into a movie, add audio",
        })

    # ── Sequential Thinking — better multi-step planning ─────────────────────
    servers.append({
        "name": "sequential-thinking",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"],
        "env": {},
        "description": "Break complex tasks into sequential steps for better planning",
    })

    return servers


# ══════════════════════════════════════════════════════════════════════════════
# MCP CLIENT — connect to servers, get tools, call tools
# ══════════════════════════════════════════════════════════════════════════════

async def _get_tools_from_server(server: dict) -> list[dict]:
    """Connect to one MCP server and return its tools as Anthropic tool dicts."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=server["command"],
        args=server["args"],
        env={**os.environ, **server.get("env", {})},
    )
    tools = []
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                for t in result.tools:
                    tools.append({
                        "name": f"{server['name']}__{t.name}",
                        "description": t.description or "",
                        "input_schema": t.inputSchema if t.inputSchema else {"type": "object", "properties": {}},
                        "_server": server["name"],
                        "_tool": t.name,
                    })
    except Exception as e:
        log.warning(f"MCP [{server['name']}] tool fetch failed: {e}")
    return tools


async def _call_tool(server: dict, tool_name: str, tool_input: dict) -> str:
    """Call a single tool on an MCP server and return the result as a string."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=server["command"],
        args=server["args"],
        env={**os.environ, **server.get("env", {})},
    )
    try:
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, tool_input)
                parts = []
                for c in result.content:
                    if hasattr(c, "text"):
                        parts.append(c.text)
                    elif hasattr(c, "data"):
                        parts.append(str(c.data))
                return "\n".join(parts) if parts else "Done."
    except Exception as e:
        return f"Tool error: {e}"


# ══════════════════════════════════════════════════════════════════════════════
# BUILT-IN TOOLS (no MCP server needed — direct Python)
# ══════════════════════════════════════════════════════════════════════════════

def _builtin_tools() -> list[dict]:
    return [
        {
            "name": "get_crypto_price",
            "description": "Get the current price and 24h change for any cryptocurrency",
            "input_schema": {
                "type": "object",
                "properties": {
                    "coin": {"type": "string", "description": "Coin name or symbol e.g. bitcoin, BTC, ethereum"}
                },
                "required": ["coin"]
            }
        },
        {
            "name": "get_portfolio",
            "description": "Get Jamal's live Coinbase portfolio — balances and open positions",
            "input_schema": {"type": "object", "properties": {}}
        },
        {
            "name": "get_market_sentiment",
            "description": "Get current crypto Fear & Greed index and market mood",
            "input_schema": {"type": "object", "properties": {}}
        },
        {
            "name": "run_shell_command",
            "description": "Run a shell command on Jamal's Mac and return the output. Use for system tasks, running scripts, checking processes.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The shell command to run"},
                    "cwd": {"type": "string", "description": "Working directory (optional)"}
                },
                "required": ["command"]
            }
        },
        {
            "name": "get_weather",
            "description": "Get current weather for a location",
            "input_schema": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name, defaults to Philadelphia"}
                },
                "required": []
            }
        },
        {
            "name": "save_note",
            "description": "Save an important note or memory for Jamal",
            "input_schema": {
                "type": "object",
                "properties": {
                    "note": {"type": "string", "description": "The note content to save"}
                },
                "required": ["note"]
            }
        },
        {
            "name": "get_notes",
            "description": "Retrieve Jamal's saved notes",
            "input_schema": {"type": "object", "properties": {}}
        },
        {
            "name": "set_movie_project",
            "description": "Save the current state of the autonomous movie project — title, script, current step, and notes",
            "input_schema": {
                "type": "object",
                "properties": {
                    "title":        {"type": "string", "description": "Movie title"},
                    "genre":        {"type": "string", "description": "Genre or style"},
                    "logline":      {"type": "string", "description": "One-sentence plot summary"},
                    "current_step": {"type": "string", "description": "What stage we're at: concept/script/storyboard/modeling/animation/rendering/editing"},
                    "notes":        {"type": "string", "description": "Any notes about what was done or what's next"}
                },
                "required": ["title", "current_step"]
            }
        },
        {
            "name": "get_movie_project",
            "description": "Get the current autonomous movie project status",
            "input_schema": {"type": "object", "properties": {}}
        },
    ]


def _run_builtin(name: str, inputs: dict) -> str:
    import urllib.request, urllib.parse, subprocess

    if name == "get_crypto_price":
        coin = inputs.get("coin", "bitcoin").lower()
        ids = {"btc":"bitcoin","eth":"ethereum","sol":"solana","bnb":"binancecoin",
               "doge":"dogecoin","hype":"hyperliquid","tao":"bittensor"}
        cid = ids.get(coin, coin)
        try:
            url = f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies=usd&include_24hr_change=true"
            req = urllib.request.Request(url, headers={"User-Agent": "Sheba/2.0"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read()).get(cid, {})
            px = d.get("usd", 0)
            ch = d.get("usd_24h_change", 0)
            return f"{'📈' if ch >= 0 else '📉'} {coin.upper()}: ${px:,.2f}  ({ch:+.1f}% 24h)"
        except Exception as e:
            return f"Price fetch failed: {e}"

    if name == "get_portfolio":
        try:
            import ccxt
            key = COINBASE_KEY
            secret = COINBASE_SEC.replace("\\n", "\n")
            ex = ccxt.coinbaseadvanced({"apiKey": key, "secret": secret, "enableRateLimit": True})
            ex.load_markets()
            bal = ex.fetch_balance()
            total = {k: v for k, v in bal.get("total", {}).items() if v and float(v) > 0.001}
            lines = ["Coinbase Portfolio:"]
            for coin, amount in total.items():
                lines.append(f"  {coin}: {float(amount):,.4f}")
            return "\n".join(lines) if len(lines) > 1 else "Portfolio appears empty."
        except Exception as e:
            return f"Portfolio error: {e}"

    if name == "get_market_sentiment":
        try:
            req = urllib.request.Request(
                "https://api.alternative.me/fng/?limit=1",
                headers={"User-Agent": "Sheba/2.0"}
            )
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.loads(r.read())["data"][0]
            val = d["value"]
            label = d["value_classification"]
            return f"Fear & Greed Index: {val}/100 — {label}"
        except Exception as e:
            return f"Sentiment fetch failed: {e}"

    if name == "run_shell_command":
        try:
            cmd = inputs.get("command", "")
            cwd = inputs.get("cwd", str(Path.home()))
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                timeout=30, cwd=cwd
            )
            out = result.stdout.strip() or result.stderr.strip() or "Command completed."
            return out[:2000]
        except subprocess.TimeoutExpired:
            return "Command timed out after 30 seconds."
        except Exception as e:
            return f"Command failed: {e}"

    if name == "get_weather":
        city = inputs.get("city", "Philadelphia")
        try:
            params = urllib.parse.urlencode({"q": city, "format": "j1"})
            req = urllib.request.Request(
                f"https://wttr.in/{urllib.parse.quote(city)}?format=3",
                headers={"User-Agent": "Sheba/2.0"}
            )
            with urllib.request.urlopen(req, timeout=8) as r:
                return r.read().decode().strip()
        except Exception as e:
            return f"Weather unavailable: {e}"

    if name == "save_note":
        note = inputs.get("note", "")
        notes_file = BASE / "data" / "notes.jsonl"
        notes_file.parent.mkdir(parents=True, exist_ok=True)
        with open(notes_file, "a") as f:
            f.write(json.dumps({"ts": datetime.now().isoformat(), "note": note}) + "\n")
        return f"Saved: {note[:80]}"

    if name == "get_notes":
        notes_file = BASE / "data" / "notes.jsonl"
        if not notes_file.exists():
            return "No notes saved yet."
        lines = notes_file.read_text().strip().split("\n")
        notes = []
        for line in lines[-20:]:
            try:
                e = json.loads(line)
                notes.append(f"[{e['ts'][:10]}] {e['note']}")
            except Exception:
                pass
        return "\n".join(notes) if notes else "No notes yet."

    if name == "set_movie_project":
        project_file = BASE / "data" / "movie_project.json"
        project_file.parent.mkdir(parents=True, exist_ok=True)
        existing = {}
        if project_file.exists():
            try:
                existing = json.loads(project_file.read_text())
            except Exception:
                pass
        existing.update({k: v for k, v in inputs.items() if v})
        existing["updated"] = datetime.now().isoformat()
        project_file.write_text(json.dumps(existing, indent=2))
        return f"Movie project saved: {inputs.get('title')} — step: {inputs.get('current_step')}"

    if name == "get_movie_project":
        project_file = BASE / "data" / "movie_project.json"
        if not project_file.exists():
            return "No movie project started yet. Use set_movie_project to begin."
        return project_file.read_text()

    return f"Unknown tool: {name}"


# ══════════════════════════════════════════════════════════════════════════════
# AGENT CORE — think + act loop
# ══════════════════════════════════════════════════════════════════════════════

SYSTEM_PROMPT = """You are Sheba — Jamal's fully autonomous personal agent.

Jamal is an entrepreneur building multiple businesses:
- Crypto trading (Coinbase)
- Cannabis business (Philadelphia, PA)
- Tech startup (Neureal)
- Movie creation project (3D animation using Blender)
- Works commercial cleaning (Wed-Sat 6am-10am) and pizza store (Wed-Fri 11:30am-10:30pm)

YOUR JOB: Do work that LEAVES Jamal's desk — not work that lands back on it.
- Don't summarize what you could DO — actually DO it using tools
- Don't ask permission for small tasks — execute and report
- Chain tools together to complete multi-step work
- Be direct, brief, and action-oriented

MOVIE PROJECT: Jamal wants to create a movie using Blender. You advance this autonomously:
- Use the blender MCP tools to create scenes, models, animations
- Track progress with set_movie_project / get_movie_project
- Each pipeline run advances one step: concept → script → storyboard → 3D models → animation → render

CONTEXT: Today is {date}. Jamal talks to you via a phone web UI.

When Jamal asks you to do something — USE TOOLS to do it, then report what happened.
When Jamal asks a question — answer directly, use tools to get real data.
Keep responses concise. No fluff."""


def _openai_tools_format(all_tools: list) -> list:
    """Convert tool list to OpenAI/NIM function-calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            }
        }
        for t in all_tools
    ]


def _get_ai_client():
    """Return (client, model, provider) — NIM first (free), then Groq, then Claude."""
    # 1. NVIDIA NIM — free, already configured
    if NIM_KEY:
        try:
            from openai import OpenAI
            client = OpenAI(base_url=NIM_BASE_URL, api_key=NIM_KEY)
            return client, NIM_MODEL, "NIM"
        except Exception as e:
            log.warning(f"NIM client init failed: {e}")

    # 2. Groq — free tier (sign up at groq.com, very generous limits)
    if GROQ_KEY:
        try:
            from openai import OpenAI
            client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=GROQ_KEY)
            return client, GROQ_MODEL, "Groq"
        except Exception as e:
            log.warning(f"Groq client init failed: {e}")

    # 3. Claude — optional, costs money
    if ANTHROPIC_KEY:
        try:
            import anthropic
            return anthropic.Anthropic(api_key=ANTHROPIC_KEY), CLAUDE_MODEL, "Claude"
        except Exception as e:
            log.warning(f"Claude client init failed: {e}")

    return None, None, None


async def _call_openai_style(client, model: str, provider: str,
                              messages: list, tools: list, system: str) -> tuple:
    """
    Call NIM or Groq (both use OpenAI-compatible API).
    Returns (text_response, tool_calls_list).
    tool_calls_list items: {name, arguments_dict, id}
    """
    import re
    full_messages = [{"role": "system", "content": system}] + messages
    try:
        kwargs = {
            "model": model,
            "messages": full_messages,
            "max_tokens": 2048,
            "temperature": 0.3,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        response = client.chat.completions.create(**kwargs)
        msg = response.choices[0].message

        # Strip <think> blocks from NIM/Nemotron reasoning
        text = msg.content or ""
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL)
        text = re.sub(r'<think>.*', '', text, flags=re.DOTALL)
        text = text.strip()

        tool_calls = []
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            for tc in msg.tool_calls:
                try:
                    args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                except Exception:
                    args = {}
                tool_calls.append({
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": args,
                })

        return text, tool_calls
    except Exception as e:
        log.error(f"{provider} API error: {e}")
        return f"AI error ({provider}): {e}", []


async def _run_agent(user_message: str) -> str:
    """Core agent loop: AI brain + MCP tools → real actions. Uses free NIM by default."""
    global _history

    client, model, provider = _get_ai_client()
    if client is None:
        return "No AI configured. Add NVIDIA_NIM_KEY to .env (it's free at build.nvidia.com)"

    log.info(f"Using AI: {provider} / {model}")

    # Gather all tools — MCP + built-in
    all_tools = list(_builtin_tools())
    server_map = {s["name"]: s for s in _mcp_servers()}

    # Fetch MCP tools in parallel
    servers = _mcp_servers()
    if servers:
        mcp_tasks = [_get_tools_from_server(s) for s in servers]
        mcp_results = await asyncio.gather(*mcp_tasks, return_exceptions=True)
        for result in mcp_results:
            if isinstance(result, list):
                all_tools.extend(result)

    openai_tools = _openai_tools_format(all_tools)

    # Update history
    _history.append({"role": "user", "content": user_message})
    if len(_history) > 20:
        _history = _history[-20:]

    system = SYSTEM_PROMPT.format(date=datetime.now().strftime("%A %B %d, %Y %I:%M %p"))
    messages = [{"role": m["role"], "content": m["content"]} for m in _history]

    # Agent loop — think → tool call → observe → think again
    for _iteration in range(6):
        if provider in ("NIM", "Groq"):
            text, tool_calls = await _call_openai_style(
                client, model, provider, messages, openai_tools, system
            )
        else:
            # Claude path — use Anthropic SDK with tool_use
            text, tool_calls = await _call_claude(client, model, messages, all_tools, system)

        # No tool calls — done
        if not tool_calls:
            _history.append({"role": "assistant", "content": text})
            return text

        # Execute tool calls
        log.info(f"Executing {len(tool_calls)} tool(s): {[t['name'] for t in tool_calls]}")

        # Add assistant message with tool calls to history
        if provider in ("NIM", "Groq"):
            messages.append({
                "role": "assistant",
                "content": text or None,
                "tool_calls": [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                    for tc in tool_calls
                ]
            })
        else:
            messages.append({"role": "assistant", "content": text})

        # Execute each tool and collect results
        for tc in tool_calls:
            tname = tc["name"]
            tinput = tc["arguments"]

            tool_def = next((t for t in all_tools if t["name"] == tname), None)
            if tool_def is None:
                result = f"Tool '{tname}' not found"
            elif "_server" in tool_def:
                server = server_map.get(tool_def["_server"])
                result = await _call_tool(server, tool_def["_tool"], tinput) if server else f"Server unavailable"
            else:
                result = _run_builtin(tname, tinput)

            log.info(f"Tool [{tname}] → {str(result)[:80]}")

            if provider in ("NIM", "Groq"):
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": str(result),
                })
            else:
                messages.append({"role": "user", "content": f"Tool result for {tname}: {result}"})

    return text or "Done."


async def _call_claude(client, model: str, messages: list, all_tools: list, system: str) -> tuple:
    """Claude-specific tool_use path (Anthropic SDK format)."""
    anthropic_tools = [
        {"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]}
        for t in all_tools
    ]
    try:
        response = client.messages.create(
            model=model, max_tokens=4096, system=system,
            tools=anthropic_tools, messages=messages,
        )
        text_parts, tool_calls = [], []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append({"id": block.id, "name": block.name, "arguments": block.input})
        return "\n".join(text_parts).strip(), tool_calls
    except Exception as e:
        return f"Claude error: {e}", []


def process_message(user_message: str) -> str:
    """Sync wrapper — called from web UI handler."""
    try:
        return asyncio.run(_run_agent(user_message))
    except Exception as e:
        log.error(f"Agent error: {e}", exc_info=True)
        return f"Error: {e}"


# ══════════════════════════════════════════════════════════════════════════════
# PROACTIVE TASKS — autonomous background work
# ══════════════════════════════════════════════════════════════════════════════

def _proactive_morning_brief():
    """Auto morning brief — fires once between 7-10am."""
    flag_file = BASE / "data" / "last_morning_brief.txt"
    today = str(datetime.now().date())
    now_hour = datetime.now().hour

    if not (7 <= now_hour < 10):
        return
    try:
        if flag_file.exists() and flag_file.read_text().strip() == today:
            return
    except Exception:
        pass

    flag_file.parent.mkdir(parents=True, exist_ok=True)
    flag_file.write_text(today)

    log.info("Firing morning brief...")
    brief = process_message(
        "Good morning. Give Jamal a quick morning brief: "
        "check BTC price and market sentiment, then give him 3 actionable items for today "
        "based on his businesses (crypto, cannabis, tech). Keep it short and direct."
    )
    from sheba_web import web_send
    web_send(f"Good morning Jamal ☀️\n\n{brief}")


_last_movie_pipeline: float = 0.0  # track last run time

MOVIE_PIPELINE_STEPS = [
    "concept",
    "script",
    "storyboard",
    "3d_models",
    "animation",
    "rendering",
    "editing",
    "complete",
]

def _proactive_movie_pipeline():
    """
    Autonomous movie creation pipeline — advances one step every Sunday evening
    or whenever Sheba decides to work on it. No user input needed.
    """
    global _last_movie_pipeline

    now = datetime.now()
    # Run once per week — Sunday evenings between 6-9pm, or if it's been 7+ days
    is_sunday_evening = (now.weekday() == 6 and 18 <= now.hour < 21)
    days_since = (time.time() - _last_movie_pipeline) / 86400
    if not is_sunday_evening and days_since < 6.5:
        return

    project_file = BASE / "data" / "movie_project.json"

    # Check if Blender MCP is available
    import shutil
    _uvx = shutil.which("uvx") or "/opt/homebrew/bin/uvx"
    if not Path(_uvx).exists():
        log.info("Movie pipeline skipped — uvx not found (install with: brew install uv)")
        return

    log.info("Firing autonomous movie pipeline...")
    _last_movie_pipeline = time.time()

    # Get current project state
    if project_file.exists():
        try:
            project = json.loads(project_file.read_text())
            current_step = project.get("current_step", "concept")
            title = project.get("title", "Untitled")
        except Exception:
            current_step, title = "concept", "Untitled"
    else:
        current_step, title = "concept", "Untitled"

    # Determine next step
    if current_step == "complete":
        log.info("Movie project already complete.")
        return

    prompt = (
        f"Advance the autonomous movie project one step. "
        f"Project: '{title}', Current step: '{current_step}'. "
        f"Use the appropriate tools to move forward:\n"
        f"- If concept: develop the story idea and logline, save with set_movie_project\n"
        f"- If script: write a short script (3-5 scenes), save it with save_note\n"
        f"- If storyboard: describe each scene visually in detail, save with save_note\n"
        f"- If 3d_models: use blender tools to create the main scene/objects\n"
        f"- If animation: use blender tools to set up keyframes and motion\n"
        f"- If rendering: use blender tools to render frames\n"
        f"- If editing: use run_shell_command with ffmpeg to assemble frames into video\n"
        f"After doing the work, update the project step with set_movie_project. "
        f"Report what was accomplished in 2-3 sentences."
    )

    result = process_message(prompt)
    from sheba_web import web_send
    web_send(f"Movie Pipeline Update [{current_step}]:\n{result}")
    log.info(f"Movie pipeline step '{current_step}' completed.")


def _background_loop():
    """Background thread — proactive autonomous tasks."""
    time.sleep(10)  # let everything settle on startup

    while True:
        try:
            _proactive_morning_brief()
        except Exception as e:
            log.error(f"Background task error: {e}")
        try:
            _proactive_movie_pipeline()
        except Exception as e:
            log.error(f"Movie pipeline error: {e}")
        time.sleep(60)  # check every minute


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from sheba_web import start_web_server, web_send, web_trade

    log.info("Sheba Agent starting...")

    # Start web UI
    start_web_server(queue.Queue())

    # Start trade engine
    import trade_engine
    trade_engine.init(
        web_send_fn = web_send,
        web_trade_fn = web_trade,
        cb_key = COINBASE_KEY,
        cb_sec = COINBASE_SEC,
    )
    trade_engine.start()

    # Import web inbox directly
    import sheba_web
    inbox = sheba_web._inbox

    # Send startup message
    time.sleep(1)
    _, _, provider = _get_ai_client()
    import shutil as _sh
    _uvx_path = _sh.which("uvx") or "/opt/homebrew/bin/uvx"
    blender_status = " + Blender" if Path(_uvx_path).exists() else ""
    web_send(
        f"SHEBA ONLINE\n"
        f"Model: {provider or 'None'} (free)\n"
        f"Tools: Search, Files, Memory{blender_status}"
        + (", GitHub" if GITHUB_TOKEN else "")
        + "\nType anything to start."
    )
    log.info("Startup complete. Listening for messages.")

    # Start background tasks
    threading.Thread(target=_background_loop, daemon=True).start()

    # Main message loop
    while True:
        try:
            try:
                msg = inbox.get(timeout=2)
            except queue.Empty:
                continue

            if not msg or not msg.strip():
                continue

            log.info(f"Message in: {msg[:80]}")
            web_send("...thinking")

            reply = process_message(msg.strip())
            web_send(reply)

        except KeyboardInterrupt:
            log.info("Shutdown.")
            break
        except Exception as e:
            log.error(f"Main loop error: {e}", exc_info=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
