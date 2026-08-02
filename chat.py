import datetime
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from curl_cffi import requests as CurlSession
except ImportError:
    sys.exit("curl_cffi is required. Run: pip install curl_cffi")

API_BASE = "https://chat.mistral.ai"
DEFAULT_FEATURES = ["beta-websearch"]
SUPPORTED_CALLBACKS = [
    "ask_user_question",
    "ask_user_confirmation",
    "enable_connector",
    "ask_retry_or_continue_rate_limit",
    "collect_workflow_input",
    "delegate_workflow_execution",
]


def _user_timezone() -> str:
    now = datetime.datetime.now().astimezone()
    total = int((now.utcoffset() or datetime.timedelta()).total_seconds())
    sign = "+" if total >= 0 else "-"
    hours, minutes = divmod(abs(total) // 60, 60)
    zone = getattr(now.tzinfo, "key", None) or time.tzname[0]
    return f"T{sign}{hours:02d}:{minutes:02d} ({zone})"


def _features() -> list[str]:
    raw = os.environ.get("MISTRAL_FEATURES")
    if not raw:
        return DEFAULT_FEATURES
    return [item.strip() for item in raw.split(",") if item.strip()]


class ApiError(RuntimeError):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body}")
        self.status = status


@dataclass
class Turn:
    role: str
    content: str


class Persona:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._data = self._load()
        self.name = self._data.get("name", "")
        self.greeting = self._data.get("greeting", "")
        self.instruction = self._data.get("system_prompt", "")

    def _load(self) -> dict:
        if not self._path.exists():
            return {}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}


class Memory:
    def __init__(self, path: Path, limit: int = 40) -> None:
        self._path = path
        self._limit = limit
        self._turns: list[Turn] = []
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            self._turns = [
                Turn(item["role"], item["content"])
                for item in payload
                if item.get("role") and item.get("content")
            ]
        except (json.JSONDecodeError, OSError, TypeError):
            self._turns = []

    def _save(self) -> None:
        payload = [{"role": turn.role, "content": turn.content} for turn in self._turns]
        self._path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def append(self, role: str, content: str) -> None:
        self._turns.append(Turn(role, content))
        if len(self._turns) > self._limit:
            self._turns = self._turns[-self._limit:]
        self._save()

    def clear(self) -> None:
        self._turns = []
        if self._path.exists():
            self._path.unlink()

    def snapshot(self) -> str:
        if not self._turns:
            return ""
        return "\n".join(f"{turn.role}: {turn.content}" for turn in self._turns)

    @property
    def size(self) -> int:
        return len(self._turns)


class ModelTracker:
    def __init__(self, default: str = "Vibe") -> None:
        self._current = default

    @property
    def current(self) -> str:
        return self._current

    def observe(self, message: dict[str, Any], patches: list[dict[str, Any]]) -> None:
        model = message.get("model")
        if isinstance(model, str) and model:
            self._current = model
            return
        for patch in patches:
            if patch.get("path") == "/model":
                value = patch.get("value")
                if isinstance(value, str) and value:
                    self._current = value
                    return


class SessionManager:
    def __init__(self, cookie: str | None = None) -> None:
        self._cookie = cookie
        self.session: CurlSession.Session | None = None

    def connect(self) -> None:
        if self.session is not None:
            self.session.close()
        self.session = CurlSession.Session(impersonate="chrome")
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
                "Accept": "application/json, text/event-stream",
                "Origin": API_BASE,
                "Referer": API_BASE + "/chat",
            }
        )
        if self._cookie:
            for part in self._cookie.split(";"):
                part = part.strip()
                if not part or "=" not in part:
                    continue
                key, value = part.split("=", 1)
                self.session.cookies.set(key, value, domain=".chat.mistral.ai", path="/")
            return
        response = self.session.get(API_BASE + "/", timeout=30)
        if response.status_code != 200 or "Just a moment" in response.text[:400]:
            raise ConnectionError(f"Cloudflare block (HTTP {response.status_code})")

    def rotate(self) -> None:
        self._cookie = None
        self.connect()

    @property
    def anonymous_id(self) -> str:
        if self.session is None:
            return ""
        return self.session.cookies.get("anonymousUser", "") or ""


class ApiClient:
    def __init__(self, sessions: SessionManager) -> None:
        self._sessions = sessions

    def _session(self) -> CurlSession.Session:
        if self._sessions.session is None:
            self._sessions.connect()
        return self._sessions.session

    def create_chat(self, text: str) -> tuple[str, str]:
        body = {
            "0": {
                "json": {
                    "content": [{"type": "text", "text": text}],
                    "transcriptionsMetadata": [],
                    "incognito": False,
                    "files": [],
                    "features": _features(),
                    "integrations": [],
                    "libraries": [],
                    "productType": "chat",
                }
            }
        }
        response = self._session().post(
            API_BASE + "/api/trpc/message.newChat?batch=1",
            data=json.dumps(body),
            timeout=90,
        )
        if response.status_code != 200:
            raise ApiError(response.status_code, response.text[:300])
        data = response.json()[0]["result"]["data"]["json"]
        return data["chatId"], data["messages"]["id"]

    def send(self, chat_id: str, message_id: str, text: str) -> CurlSession.Response:
        payload = {
            "chatId": chat_id,
            "mode": "append",
            "messageInput": [{"type": "text", "text": text}],
            "messageFiles": [],
            "messageId": message_id,
            "features": _features(),
            "libraries": [],
            "integrations": [],
            "disabledFeatures": [],
            "reviewComments": [],
            "preventFeaturesAndIntegrationsPersistence": False,
            "transcriptionsMetadata": [],
            "clientPromptData": {
                "currentDate": datetime.date.today().isoformat(),
                "userTimezone": _user_timezone(),
            },
            "stableAnonymousIdentifier": self._sessions.anonymous_id,
            "supportedTaskCallbacks": SUPPORTED_CALLBACKS,
            "boostMode": False,
        }
        return self._session().post(
            API_BASE + "/api/chat",
            data=json.dumps(payload),
            stream=True,
            timeout=180,
        )


class StreamParser:
    def __init__(self, tracker: ModelTracker) -> None:
        self._tracker = tracker
        self._buffers: dict[int, list[str]] = {}

    def parse(self, response: CurlSession.Response) -> str:
        self._buffers = {}
        answer = ""
        for raw in response.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", errors="ignore").strip()
            if ":" not in line:
                continue
            try:
                event = json.loads(line.split(":", 1)[1])
            except (ValueError, IndexError):
                continue
            if not isinstance(event, dict):
                continue
            data = event.get("json")
            if not isinstance(data, dict) or data.get("type") != "message":
                continue
            patches = data.get("patches") or []
            self._tracker.observe(data, patches)
            for patch in patches:
                op = patch.get("op")
                path = patch.get("path", "")
                value = patch.get("value")
                if op == "replace" and path == "/contentChunks":
                    self._buffers = {
                        index: [chunk.get("text", "")]
                        for index, chunk in enumerate(value or [])
                    }
                elif path.startswith("/contentChunks/") and path.endswith("/text"):
                    try:
                        index = int(path.split("/")[2])
                    except (IndexError, ValueError):
                        continue
                    text = value or ""
                    if op == "replace":
                        self._buffers[index] = [text]
                    else:
                        self._buffers.setdefault(index, []).append(text)
            full = "".join("".join(parts) for parts in self._buffers.values())
            if len(full) > len(answer):
                print(full[len(answer):], end="", flush=True)
                answer = full
        print()
        return answer


class ChatEngine:
    def __init__(
        self,
        api: ApiClient,
        sessions: SessionManager,
        memory: Memory,
        persona: Persona,
        tracker: ModelTracker,
        parser: StreamParser,
        max_retries: int = 3,
    ) -> None:
        self._api = api
        self._sessions = sessions
        self._memory = memory
        self._persona = persona
        self._tracker = tracker
        self._parser = parser
        self._max_retries = max_retries
        self._chat_id: str | None = None
        self._message_id: str | None = None

    def ask(self, prompt: str) -> str:
        attempt = 0
        while True:
            attempt += 1
            try:
                if self._chat_id is None:
                    text = self._compose_context(prompt)
                    self._chat_id, self._message_id = self._api.create_chat(text)
                    message_id = self._message_id
                else:
                    text = prompt
                    message_id = str(uuid.uuid4())
                response = self._api.send(self._chat_id, message_id, text)
                if response.status_code != 200:
                    raise ApiError(response.status_code, response.text[:300])
                return self._parser.parse(response)
            except ApiError as error:
                if error.status != 429 or attempt > self._max_retries:
                    raise
                self._rotate()
            except Exception:
                if attempt > self._max_retries:
                    raise
                self._rotate()

    def remember(self, prompt: str, answer: str) -> None:
        self._memory.append("user", prompt)
        self._memory.append("assistant", answer)

    def reset(self) -> None:
        self._memory.clear()
        self._chat_id = None
        self._message_id = None

    def _rotate(self) -> None:
        print("[rate limit: ganti identitas dan sesi baru]", file=sys.stderr)
        self._chat_id = None
        self._message_id = None
        self._sessions.rotate()

    def _compose_context(self, prompt: str) -> str:
        parts = []
        if self._persona.instruction:
            parts.append(self._persona.instruction)
        snapshot = self._memory.snapshot()
        if snapshot:
            parts.append(f"Percakapan kita sebelumnya:\n{snapshot}")
        parts.append(f"Pesan dari sayang: {prompt}")
        return "\n\n".join(parts)


class InteractiveChat:
    def __init__(
        self, engine: ChatEngine, tracker: ModelTracker, persona: Persona
    ) -> None:
        self._engine = engine
        self._tracker = tracker
        self._persona = persona

    def run(self) -> None:
        name = self._persona.name or "Vibe"
        print(f"{name} — Model: {self._tracker.current}")
        if self._persona.greeting:
            print(self._persona.greeting)
        print("Ketik /exit untuk keluar, /reset untuk menghapus memori, /model untuk melihat model.")
        while True:
            try:
                prompt = input("\nyou > ").strip()
            except EOFError:
                print()
                return
            if not prompt:
                continue
            if prompt in ("/exit", "/quit", "/bye"):
                return
            if prompt == "/reset":
                self._engine.reset()
                print("memori dihapus.")
                continue
            if prompt == "/model":
                print(f"Model: {self._tracker.current}")
                continue
            answer = self._engine.ask(prompt)
            self._engine.remember(prompt, answer)
            print(f"[model: {self._tracker.current}]")


def main() -> None:
    cookie = os.environ.get("MISTRAL_COOKIE") or None
    memory_path = Path(os.environ.get("MISTRAL_MEMORY_FILE", ".chat_memory.json"))
    prompt_path = Path(os.environ.get("MISTRAL_PROMPT_FILE", "prompt.json"))
    max_retries = int(os.environ.get("MISTRAL_RETRIES", "3"))

    sessions = SessionManager(cookie)
    api = ApiClient(sessions)
    memory = Memory(memory_path)
    persona = Persona(prompt_path)
    tracker = ModelTracker()
    parser = StreamParser(tracker)
    engine = ChatEngine(api, sessions, memory, persona, tracker, parser, max_retries)
    InteractiveChat(engine, tracker, persona).run()


if __name__ == "__main__":
    main()
