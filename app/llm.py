"""LLM provider switch for the conversational agent.

LLM_PROVIDER:
- claude-cli  : runs the local Claude Code CLI (`claude -p`) on the operator's Claude login. Development / single PC.
- anthropic   : official Anthropic SDK with ANTHROPIC_API_KEY. Use this for the paid API plan / production.
- none        : no model; callers fall back to rule-based behaviour.

The CLI runs with every tool disabled, no MCP servers, no settings files and no session persistence,
so user text can never reach the operator's files or shell.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from .config import settings


class LLMError(RuntimeError):
    pass


class LLMUnavailable(LLMError):
    pass


@dataclass
class Turn:
    role: str  # user | assistant
    content: str


_slots = threading.BoundedSemaphore(max(1, settings.llm_concurrency))


def available() -> bool:
    if settings.llm_provider == 'claude-cli':
        return bool(shutil.which(settings.claude_cli_path))
    if settings.llm_provider == 'anthropic':
        return bool(os.getenv('ANTHROPIC_API_KEY'))
    return False


def complete(system: str, turns: list[Turn], max_tokens: int = 4000) -> str:
    """Return the assistant's text for the conversation. Raises LLMError on failure."""
    if not turns or turns[-1].role != 'user':
        raise ValueError('conversation must end with a user turn')
    if settings.llm_provider == 'none':
        raise LLMUnavailable('LLM_PROVIDER=none')
    with _slots:
        if settings.llm_provider == 'claude-cli':
            return _claude_cli(system, turns)
        if settings.llm_provider == 'anthropic':
            return _anthropic(system, turns, max_tokens)
    raise LLMUnavailable(f'unknown LLM_PROVIDER {settings.llm_provider!r}')


def _transcript(turns: list[Turn]) -> str:
    # `claude -p` takes one prompt, so earlier turns are replayed as a labelled transcript.
    if len(turns) == 1:
        return turns[0].content
    lines = ['<conversation_so_far>']
    for t in turns[:-1]:
        lines.append(f'[{"사용자" if t.role == "user" else "에이전트"}]\n{t.content}')
    lines.append('</conversation_so_far>\n\n[사용자의 새 메시지]')
    lines.append(turns[-1].content)
    return '\n\n'.join(lines)


def _claude_cli(system: str, turns: list[Turn]) -> str:
    exe = shutil.which(settings.claude_cli_path)
    if not exe:
        raise LLMUnavailable(f'Claude CLI not found: {settings.claude_cli_path}')
    args = [exe, '-p', '--output-format', 'json', '--tools', '', '--no-session-persistence',
            '--setting-sources', '', '--strict-mcp-config', '--disable-slash-commands', '--system-prompt', system]
    if settings.llm_model:
        args += ['--model', settings.llm_model]
    env = {k: v for k, v in os.environ.items() if k != 'ANTHROPIC_API_KEY'}  # use the operator's Claude login
    try:
        proc = subprocess.run(args, input=_transcript(turns), capture_output=True, text=True, encoding='utf-8',
                              timeout=settings.llm_timeout_seconds, cwd=tempfile.gettempdir(), env=env)
    except subprocess.TimeoutExpired as e:
        raise LLMError(f'Claude CLI timed out after {settings.llm_timeout_seconds}s') from e
    try:
        result = json.loads(proc.stdout)
    except ValueError as e:
        raise LLMError(f'Claude CLI returned no JSON (exit {proc.returncode}): {proc.stderr.strip()[:300]}') from e
    if result.get('is_error'):
        raise LLMError(f'Claude CLI error: {str(result.get("result") or result.get("subtype"))[:300]}')
    return str(result.get('result') or '')


def _anthropic(system: str, turns: list[Turn], max_tokens: int) -> str:
    try:
        import anthropic
    except ImportError as e:
        raise LLMUnavailable('pip install anthropic') from e
    client = anthropic.Anthropic(timeout=settings.llm_timeout_seconds)
    try:
        response = client.messages.create(
            model=settings.llm_model or 'claude-opus-5-5',
            max_tokens=max_tokens,
            # The system prompt is identical for every user, so it is cached across conversations.
            system=[{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
            messages=[{'role': t.role, 'content': t.content} for t in turns],
            output_config={'effort': settings.llm_effort},
        )
    except anthropic.APIError as e:
        raise LLMError(f'Anthropic API error: {e}') from e
    if response.stop_reason == 'refusal':
        raise LLMError('model declined the request')
    return ''.join(b.text for b in response.content if b.type == 'text')
