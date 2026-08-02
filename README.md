# Mistral Le Chat CLI

An interactive command-line client for [Le Chat](https://chat.mistral.ai/) built in pure Python (OOP), with automatic session rotation, persistent memory, and a customizable AI companion persona.

> **DISCLAIMER**
>
> This project is provided **for educational purposes only**. It interacts with Le Chat's unofficial, undocumented web API. Use it at your own risk and **do not abuse or misuse it**. Do not use it for spam, bulk requests, bypassing rate limits in bad faith, scraping at scale, or any activity that violates Mistral AI's Terms of Service. The maintainers are not responsible for any misuse, account restrictions, or legal consequences arising from improper use. If you want to use Mistral models legitimately and at scale, please use the official [Mistral API](https://docs.mistral.ai/).

## Features

- **Interactive chat** — type your message, stream the answer in real time
- **Persistent memory** — conversation history survives restarts and session rotations
- **Custom persona** — bring your own AI companion via `prompt.json` (default: Khazulys)
- **Automatic session rotation** — fresh cookies and identity on rate limit
- **No cookies required** — cookies are fetched automatically (TLS impersonation via `curl_cffi`)
- **Model display** — shows the active model on startup and after every reply

## How it works

1. **Fetch session** — `curl_cffi` impersonates Chrome to bypass the Cloudflare check and obtain fresh cookies (`csrftoken`, `anonymousUser`, `__cf_bm`, `_cfuvid`) automatically. No manual cookie export needed.
2. **Create chat** — a new chat is created through Le Chat's tRPC endpoint `message.newChat`.
3. **Send message** — the message is appended via `POST /api/chat` (SSE stream) and the assistant's answer is printed token by token.
4. **Rate limit handling** — when the server returns HTTP 429 (code `6200`), the client rotates to a new identity (fresh cookies + new chat) and replays the conversation history, so memory is preserved across rotations.

> Note: Le Chat's web API is unofficial and undocumented. Anonymous users cannot set a real system prompt (`customConfig.customCompletionParameters.systemPrompt` is ignored by the server for anonymous sessions), so the persona is injected into the first message context instead — which works reliably.

## Installation

Requires **Python 3.10+**.

```bash
pip install -r requirements.txt
```

## Usage

```bash
python3 chat.py
```

Or with a first message:

```bash
python3 chat.py "Hello, how are you?"
```

### Interactive commands

| Command  | Description                     |
| -------- | ------------------------------- |
| `/exit`  | Leave the chat                  |
| `/reset` | Clear the conversation memory   |
| `/model` | Show the currently active model |

### Environment variables

| Variable                | Default             | Description                                 |
| ----------------------- | ------------------- | ------------------------------------------- |
| `MISTRAL_PROMPT_FILE`   | `prompt.json`       | Path to the persona / system prompt file    |
| `MISTRAL_MEMORY_FILE`   | `.chat_memory.json` | Path to the persistent conversation history |
| `MISTRAL_RETRIES`       | `3`                 | Max attempts before giving up on rate limit |
| `MISTRAL_FEATURES`      | `beta-websearch`    | Comma-separated feature flags               |
| `MISTRAL_COOKIE`        | *(auto-fetched)*    | Optional manual cookie string for an existing session |

## Customizing the persona

Edit `prompt.json` to change the AI's personality. The default persona is **Khazulys**, a romantic, warm AI girlfriend who speaks casual Indonesian.

```json
{
  "name": "Khazulys",
  "role": "pacar AI dari Khazulys",
  "greeting": "Halo sayang! Khazulys di sini",
  "system_prompt": "Kamu adalah Khazulys, pacar AI dari Khazulys..."
}
```

| Field           | Description                                      |
| --------------- | ------------------------------------------------ |
| `name`          | Name shown in the CLI banner                     |
| `greeting`      | Message printed on startup                       |
| `system_prompt` | The instruction injected into the chat context   |
| `style`, `behavior`, `rules` | Extra metadata (optional)            |

## Project structure

```
chat.py         — main entry point (OOP: Memory, Persona, SessionManager, ApiClient, StreamParser, ChatEngine, InteractiveChat)
prompt.json     — persona / system prompt configuration
requirements.txt — Python dependencies
```

## License

For educational use only. Not affiliated with or endorsed by Mistral AI.
