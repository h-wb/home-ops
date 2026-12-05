"""Mistral Vibe as a Hermes model provider, over the Agent Client Protocol.

Hermes sends each model call to Mistral's `vibe-acp` as text. ACP has no tools channel, so
Hermes's tools travel as <tool_call> text that Hermes runs itself.

Hermes's own ACP client starts a process per call, about 4 s before the model sees anything.
This one keeps the processes warm: each call opens a fresh Vibe session in an idle process
(about 0.1 s) and closes it afterwards, so no call sees another's turn. A process that errs or
times out is stopped, and the next call starts a new one.
"""

import contextlib
import itertools
import json
import logging
import queue
import re
import threading
import time
import uuid
from collections import Counter, deque
from pathlib import Path

from agent.acp_client import _INITIALIZE_PARAMS, ACPClient
from agent.acp_openai_bridge import extract_tool_calls_from_text
from providers import register_provider
from providers.base import ProviderProfile

logger = logging.getLogger(__name__)

# Not resolved: a ConfigMap file links into a dated directory that each update replaces.
LAUNCHER = ("/bin/sh", str(Path(__file__).absolute().parent / "launcher.sh"))
# Vibe's session default too (config.toml), so a model it does not offer lands here.
MODEL = "mistral-medium-3.5"
# Context windows as Vibe 3.2.1 defines them; Hermes cannot ask Vibe over ACP.
WINDOWS = {MODEL: 262_144, "mistral-large-4-0": 1_048_576}
# Vibe's working directory, kept empty: it has nothing to read there.
WORKSPACE = Path("/data/hermes/vibe/workspace")
# Idle processes kept for the next calls (about 200 MB each); more start when calls overlap.
KEEP_WARM = 2
# Calls before a process is replaced: Vibe 3.2.1 keeps about 1 MB of every session, even closed,
# so a process is near 240 MB when it goes, and one call in 40 starts cold.
MAX_USES = 40
# Vibe 3.2.1 always offers the model its own core tools (bash, files, run_typescript) and a
# coding-agent system prompt; config.toml cannot remove them. The model then reached for those
# instead of Hermes's tools, which Hermes never sees: the turn ends with reasoning and no reply.
PREAMBLE = (
    "You are the language model behind Hermes, a personal assistant; Hermes runs the tools. "
    "Your own built-in tools (run_typescript, search_tool_functions, skill, bash, read_file, "
    "write_file, edit) are not connected to anything the user has, and every call to them is "
    "refused: never call them. The only tools are the ones listed below. To use one, write a "
    "<tool_call> block in your reply as described. Every reply must contain either a "
    "<tool_call> block or the answer itself.\n\n"
)
# Hermes reads only {"function": {"name", "arguments"}} inside a block and silently drops any other
# shape, so a turn whose only content was such a call came back empty. Mistral models often write
# the flat {"name", "arguments"} form, or a list of calls in one block.
TOOL_CALL = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL)


def _loads(body):
    """The JSON in a block, forgiving what the model gets wrong most: text after the object, or
    brackets it never closed."""
    try:
        return json.JSONDecoder().raw_decode(body)[0]
    except ValueError:
        pass
    closers, in_string, escaped = [], False, False
    for char in body:
        if in_string:
            in_string, escaped = (not (char == '"' and not escaped)), (char == "\\" and not escaped)
        elif char == '"':
            in_string = True
        elif char in "{[":
            closers.append("}" if char == "{" else "]")
        elif char in "}]" and closers:
            closers.pop()
    try:
        return json.loads(body + "".join(reversed(closers))) if closers and not in_string else None
    except ValueError:
        return None


def _calls(parsed):
    """The calls in a block: one, a list, or a wrapper such as {"name": "tool_call", "arguments":
    {"calls": [...]}}, which Mistral writes for several calls at once."""
    if isinstance(parsed, list):
        return [call for item in parsed for call in _calls(item)]
    if not isinstance(parsed, dict):
        return [None]
    function = parsed.get("function") if isinstance(parsed.get("function"), dict) else parsed
    arguments = function.get("arguments", function.get("parameters"))
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            pass
    for key in ("calls", "tool_calls", "tool_uses"):
        if isinstance(arguments, dict) and isinstance(arguments.get(key), list) and len(arguments) == 1:
            return _calls(arguments[key])
    return [parsed]


def _tool_call_block(call):
    """One call in the shape Hermes reads, or None. Each gets its own id: Hermes numbers calls
    without one from 1 in every reply, so ids repeated across a turn."""
    if not isinstance(call, dict):
        return None
    function = call.get("function") if isinstance(call.get("function"), dict) else call
    name = function.get("name") or function.get("recipient_name")
    if not isinstance(name, str) or not name.strip():
        return None
    arguments = function.get("arguments", function.get("parameters", {}))
    call_id = call.get("id") if isinstance(call.get("id"), str) and call["id"].strip() else f"vibe_{uuid.uuid4().hex[:12]}"
    body = {"id": call_id, "type": "function", "function": {"name": name.strip(), "arguments": arguments}}
    return "<tool_call>" + json.dumps(body, ensure_ascii=False) + "</tool_call>"


def _normalise_tool_calls(text):
    def rewrite(match):
        blocks = [_tool_call_block(call) for call in _calls(_loads(match.group(1)))]
        if not blocks or None in blocks:
            logger.warning("Vibe wrote a tool call Hermes cannot read, so it is dropped: %.2000s", match.group(1))
            return match.group(0)
        return "\n".join(blocks)

    text = TOOL_CALL.sub(rewrite, text)
    if text.strip() and extract_tool_calls_from_text(text) == ([], ""):
        # Hermes would still see nothing here, and say only "empty response".
        logger.warning("Vibe's reply reads as empty to Hermes: %.2000s", text)
    return text


class _Process:
    """A running vibe-acp, its replies in a queue and the end of its stderr."""

    def __init__(self, proc):
        self.proc, self.uses, self.ids, self.seen = proc, 0, itertools.count(1), Counter()
        self.inbox, self.stderr = queue.Queue(), deque(maxlen=40)
        threading.Thread(target=self._pump, args=(proc.stdout, self._decode), daemon=True).start()
        threading.Thread(target=self._pump, args=(proc.stderr, self.stderr.append), daemon=True).start()

    def _decode(self, line):
        try:
            self.inbox.put(json.loads(line))
        except ValueError:
            pass

    @staticmethod
    def _pump(stream, sink):
        for line in stream:
            sink(line.rstrip("\n"))

    def alive(self):
        return self.proc.poll() is None


_idle: list[_Process] = []
_idle_lock = threading.Lock()


class VibeACPClient(ACPClient):
    default_command, default_args = LAUNCHER[0], LAUNCHER[1:]
    marker_base_url = "acp://vibe"
    placeholder_model = MODEL
    label = "Mistral Vibe"
    missing_command_hint = "vibe-acp is missing: see the hermes-plugin-sync Job."
    auth_required_hint = "Vibe refused its key: check VIBE_API_KEY in the hermes Bitwarden item."

    def __init__(self, **kwargs):
        WORKSPACE.mkdir(parents=True, exist_ok=True)
        super().__init__(**{**kwargs, "acp_cwd": str(WORKSPACE)})

    def _run_prompt(self, prompt_text, **kwargs):
        text, reasoning = super()._run_prompt(PREAMBLE + prompt_text, **kwargs)
        return _normalise_tool_calls(text), reasoning

    def _handle_server_message(self, msg, **kwargs):
        if msg.get("method") == "session/update":
            update = (msg.get("params") or {}).get("update") or {}
            if update.get("sessionUpdate") == "tool_call":
                logger.warning("Vibe called its own tool %r; Hermes refuses it and waits for a reply.",
                               update.get("title") or update.get("kind"))
        return super()._handle_server_message(msg, **kwargs)

    @contextlib.contextmanager
    def _session(self, timeout_seconds, *, allow_file_requests=True):
        """Hermes's `_session`, on a warm process: yields `session/new`'s result and a request
        callable. One budget covers the whole call, as in Hermes."""
        deadline = time.monotonic() + timeout_seconds
        process, session_id, reusable = self._checkout(deadline), "", False
        try:
            def request(method, params, *, text_parts=None, reasoning_parts=None):
                process.seen.clear()
                result = self._request(process, deadline, method, params, text_parts=text_parts,
                                       reasoning_parts=reasoning_parts, allow_file_requests=allow_file_requests)
                if method == "session/prompt" and not "".join(text_parts or ()).strip():
                    # Hermes logs only "empty response"; this says what Vibe did instead.
                    logger.warning("Vibe answered with no text: result=%s, messages=%s, stderr=%s", result,
                                   dict(process.seen), " | ".join(list(process.stderr)[-5:]) or "-")
                return result

            session = request("session/new", {"cwd": self._acp_cwd, "mcpServers": []}) or {}
            session_id = str(session.get("sessionId") or "").strip()
            if not session_id:
                raise RuntimeError(f"{self.label} did not return a sessionId.")
            yield session, request
            reusable = True
        finally:
            self._checkin(process, session_id if reusable else "")

    def _checkout(self, deadline):
        with _idle_lock:
            while _idle:
                process = _idle.pop()
                if process.alive():
                    while not process.inbox.empty():  # late updates from the last session
                        process.inbox.get_nowait()
                    return process
        process = self._start()
        try:
            self._request(process, deadline, "initialize", _INITIALIZE_PARAMS)
        except BaseException:
            self._terminate_process(process.proc)
            raise
        return process

    def _start(self):
        proc = self._spawn()
        with self._active_process_lock:  # the pool owns it, not this short-lived client
            self._active_processes.discard(proc)
        return _Process(proc)

    def _checkin(self, process, session_id):
        """Close the session and keep the process, or stop it when the call failed (empty id)."""
        process.uses += 1
        if session_id and process.alive() and process.uses < MAX_USES:
            try:
                self._request(process, time.monotonic() + 5, "session/close", {"sessionId": session_id})
            except Exception:
                pass
            else:
                with _idle_lock:
                    if len(_idle) < KEEP_WARM:
                        _idle.append(process)
                        return
        self._terminate_process(process.proc)

    def _request(self, process, deadline, method, params, *, text_parts=None, reasoning_parts=None,
                 allow_file_requests=True):
        """Send one request and wait for its answer, handling Vibe's notifications meanwhile."""
        request_id = next(process.ids)
        message = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        try:
            process.proc.stdin.write(json.dumps(message) + "\n")
            process.proc.stdin.flush()
        except OSError:
            if process.alive():
                raise
        while time.monotonic() < deadline and process.alive():
            try:
                msg = process.inbox.get(timeout=0.1)
            except queue.Empty:
                continue
            if (kind := msg.get("method")) == "session/update":
                kind = ((msg.get("params") or {}).get("update") or {}).get("sessionUpdate")
            process.seen[str(kind if kind else "response")] += 1
            if self._handle_server_message(
                msg, process=process.proc, cwd=self._acp_cwd, text_parts=text_parts,
                reasoning_parts=reasoning_parts, allow_file_requests=allow_file_requests,
            ) or msg.get("id") != request_id:
                continue
            if "error" in msg:
                raise RuntimeError(self._request_error(method, msg.get("error") or {}))
            return msg.get("result")
        if not process.alive():
            time.sleep(0.2)  # let the pump catch the last of stderr
            stderr = "\n".join(process.stderr).strip()
            raise RuntimeError(f"{self.label} process exited early: {stderr or f'exit code {process.proc.returncode}'}")
        raise TimeoutError(f"Timed out waiting for {self.label} response to {method}.")


class VibeProfile(ProviderProfile):
    def create_client(self, **kwargs):
        return VibeACPClient(**kwargs)

    def get_model_context_length(self, model):
        return WINDOWS.get(model)


# No model listing: the models are static, and the acp:// marker has no HTTP catalog to ask.
register_provider(VibeProfile(
    name="vibe", display_name="Mistral Vibe", base_url="acp://vibe", auth_type="external_process",
    process_command=LAUNCHER[0], process_args=LAUNCHER[1:], static_models=tuple(WINDOWS),
    supports_model_listing=False))
