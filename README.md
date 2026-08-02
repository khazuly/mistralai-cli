# Mistral Le Chat CLI

## Overview

An interactive command-line client for [Le Chat](https://chat.mistral.ai/), written in pure Python with an object-oriented design. It provides a chat REPL with streaming replies, persistent conversation memory that survives restarts, a customizable AI persona loaded from a JSON file, and automatic session rotation when the service applies rate limits.

The project is self-contained: one dependency, no API keys, and no manual cookie setup. It is intended as a technical experiment with the web interface of Le Chat, not as a production tool.

## Disclaimer

This project was built for **educational purposes and technical exploration**. It talks to the **unofficial, undocumented web endpoint** used by the Mistral Le Chat web application.

- The endpoint may **change or stop working at any time** without notice.
- This project is **not affiliated with or endorsed by Mistral AI** in any way.
- You are responsible for how you use it. If you need a stable, supported way to use Mistral models, the official [Mistral API](https://docs.mistral.ai/) is the right choice.

## Features

- **Interactive chat** — a REPL where answers are streamed token by token
- **Persistent memory** — the last 40 turns are saved to disk and survive restarts and session rotations
- **Custom persona** — the assistant's personality is fully defined in `prompt.json`
- **Automatic rate-limit recovery** — on HTTP 429 the client rotates to a fresh identity, creates a new chat, and replays the conversation history
- **No cookie export** — cookies are fetched automatically through Chrome TLS impersonation (`curl_cffi`)
- **Model label** — the active model name is shown on startup and after every reply

## How it works

1. **Session setup** — `SessionManager` opens a `curl_cffi` session impersonating Chrome and fetches `https://chat.mistral.ai/`, which yields fresh cookies (`csrftoken`, `anonymousUser`, `__cf_bm`, `_cfuvid`). No manual cookie handling is required.
2. **Chat creation** — the first message of a session is composed from the persona instruction, the saved memory snapshot, and the user prompt, then sent to the tRPC procedure `message.newChat` to obtain a `chatId`.
3. **Message exchange** — the message is appended to the chat via `POST /api/chat` with `mode: "append"`. The server replies with an SSE stream, which `StreamParser` decodes and prints incrementally.
4. **Rate-limit recovery** — if the server answers with HTTP 429 (Le Chat code `6200`), `ChatEngine` rotates the identity (fresh session, fresh cookies, fresh chat) and retries, replaying memory so the conversation continues seamlessly. The number of attempts is controlled by `MISTRAL_RETRIES`.
5. **Memory** — every user prompt and assistant answer is appended to the memory file (rolling window of 40 turns).

## Requirements

- Python 3.10+ (the code uses `str | None` type hints and `dict[str, ...]` generics)
- `curl_cffi` (pinned in `requirements.txt`)

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```bash
python3 chat.py
```

The CLI prints a banner with the persona name and the active model, then shows a `you >` prompt. Type a message and press Enter; the answer is streamed to the terminal.

Example session:

```
shinta — Model: Vibe
Halo sayang! shinta di sini
Ketik /exit untuk keluar, /reset untuk menghapus memori, /model untuk melihat model.

you > Kamu siapa?
...
[model: Vibe]
```

### Interactive commands

| Command   | Description                          |
| --------- | ------------------------------------ |
| `/exit`   | Leave the chat (also `/quit`, `/bye`)|
| `/reset`  | Clear the conversation memory        |
| `/model`  | Show the currently active model      |

## Configuration / environment variables

All configuration is read from environment variables with sensible defaults.

| Variable              | Default             | Description                                          |
| --------------------- | ------------------- | ---------------------------------------------------- |
| `MISTRAL_PROMPT_FILE` | `prompt.json`       | Path to the persona / system prompt file             |
| `MISTRAL_MEMORY_FILE` | `.chat_memory.json` | Path to the persistent conversation history          |
| `MISTRAL_RETRIES`     | `3`                 | Maximum attempts before giving up on rate limit      |
| `MISTRAL_FEATURES`    | `beta-websearch`    | Comma-separated feature flags sent with each message |
| `MISTRAL_COOKIE`      | *(auto-fetched)*    | Optional manual cookie string for an existing session |

Example:

```bash
MISTRAL_PROMPT_FILE=/path/to/persona.json python3 chat.py
```

## Persona customization

The assistant's personality is defined in `prompt.json`. The client reads three fields:

| Field           | Description                                          |
| --------------- | ---------------------------------------------------- |
| `name`          | Name displayed in the CLI banner                     |
| `greeting`      | Message printed on startup                           |
| `system_prompt` | Instruction injected into the first message of every session |

The file may also contain extra metadata (`role`, `language`, `style`, `behavior`, `rules`) that is not read by the client but can be useful for other tools or documentation.

The default persona is a romantic AI girlfriend named **shinta** who speaks casual Indonesian and uses affectionate language. To change the persona, edit `prompt.json` — no code changes are needed.

## Project structure

```
.
├── chat.py          # main entry point; OOP client
│                    #   (Persona, Memory, ModelTracker, SessionManager,
│                    #    ApiClient, StreamParser, ChatEngine, InteractiveChat)
├── prompt.json      # persona / system prompt configuration
├── requirements.txt # Python dependencies
├── README.md        # this file
└── .gitignore       # ignores memory file, cache, and virtual envs
```

## Known limitations

- **Unofficial API** — the endpoint is undocumented and can change or break at any time.
- **Model label is a fallback** — the server does not return a model name for anonymous sessions, so the label stays at the default (`Vibe`). `ModelTracker` updates automatically if the server ever includes a model name.
- **Persona is context-injected** — Le Chat ignores the official `systemPrompt` parameter for anonymous users, so the persona is prepended to the first message instead. This is reliable but not a true system message.
- **Rate limits are per identity** — heavy usage triggers HTTP 429; recovery works by rotating identity, which requires the same overall limits on the Le Chat service.
- **Plain-text memory** — conversation history is stored as JSON on disk; keep `MISTRAL_MEMORY_FILE` out of public repositories.
- **Cloudflare** — in some network environments the initial page fetch may be challenged; the session fails with a connection error in that case.

## License

No license file is included. The project is shared for educational and reference purposes. It is not affiliated with or endorsed by Mistral AI.
