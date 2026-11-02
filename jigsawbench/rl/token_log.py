"""Per-turn token accounting for C0 / harness audits.

Records prompt / image / completion token counts and, when the server returns
them, prompt token ids. Also tracks context growth and whether prior image
parts remain in the chat messages.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TurnTokens:
    turn: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    # When vLLM/HF returns prompt_token_ids (or we tokenize locally):
    prompt_token_ids: list[int] | None = None
    completion_token_ids: list[int] | None = None
    n_prompt_token_ids: int | None = None
    n_completion_token_ids: int | None = None
    # Image accounting
    n_image_parts_in_messages: int = 0
    n_image_parts_this_turn_obs: int = 0
    estimated_image_tokens: int | None = None
    usage_raw: dict = field(default_factory=dict)
    # Context growth
    n_messages: int = 0
    approx_message_chars: int = 0
    old_images_still_in_context: bool = False
    tool_parse_failures: int = 0
    finish_reason: str | None = None
    has_reasoning_content: bool = False  # must stay False when thinking off


def count_image_parts(messages: list[dict]) -> int:
    n = 0
    for msg in messages:
        content = msg.get('content')
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                t = part.get('type')
                if t in ('image_url', 'image', 'input_image'):
                    n += 1
                elif t == 'image_url' or 'image_url' in part:
                    n += 1
        # OpenAI tool role sometimes embeds images in content list only
    return n


def approx_chars(messages: list[dict]) -> int:
    return len(json.dumps(messages, ensure_ascii=False))


class EpisodeTokenLog:
    def __init__(self, path: Path, meta: dict | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open('w', encoding='utf-8')
        self.turns: list[TurnTokens] = []
        self.meta = meta or {}
        self._write({'type': 'episode_start', **self.meta})

    def _write(self, obj: dict):
        self._fh.write(json.dumps(obj, ensure_ascii=False) + '\n')
        self._fh.flush()

    def record_turn(self, turn: TurnTokens):
        self.turns.append(turn)
        row = {'type': 'turn', **asdict(turn)}
        self._write(row)

    def record_from_response(
        self,
        turn: int,
        messages_before: list[dict],
        response: Any,
        *,
        new_obs_images: int = 0,
        estimated_image_tokens: int | None = None,
        tool_parse_failures: int = 0,
        prompt_token_ids: list[int] | None = None,
        completion_token_ids: list[int] | None = None,
    ) -> TurnTokens:
        usage = getattr(response, 'usage', None)
        usage_dict = {}
        prompt_tokens = completion_tokens = total_tokens = None
        if usage is not None:
            if hasattr(usage, 'model_dump'):
                usage_dict = usage.model_dump()
            elif isinstance(usage, dict):
                usage_dict = usage
            else:
                usage_dict = dict(getattr(usage, '__dict__', {}) or {})
            prompt_tokens = usage_dict.get('prompt_tokens')
            completion_tokens = usage_dict.get('completion_tokens')
            total_tokens = usage_dict.get('total_tokens')
            # Some servers put prompt_tokens_details.cached_tokens etc.
        choice = response.choices[0] if getattr(response, 'choices', None) else None
        finish = getattr(choice, 'finish_reason', None) if choice else None
        msg = getattr(choice, 'message', None) if choice else None
        reasoning = bool(getattr(msg, 'reasoning_content', None) or getattr(msg, 'reasoning', None)) if msg else False
        n_images = count_image_parts(messages_before)
        tt = TurnTokens(
            turn=turn,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            prompt_token_ids=prompt_token_ids,
            completion_token_ids=completion_token_ids,
            n_prompt_token_ids=len(prompt_token_ids) if prompt_token_ids is not None else None,
            n_completion_token_ids=len(completion_token_ids) if completion_token_ids is not None else None,
            n_image_parts_in_messages=n_images,
            n_image_parts_this_turn_obs=new_obs_images,
            estimated_image_tokens=estimated_image_tokens,
            usage_raw=usage_dict,
            n_messages=len(messages_before),
            approx_message_chars=approx_chars(messages_before),
            old_images_still_in_context=n_images > new_obs_images,
            tool_parse_failures=tool_parse_failures,
            finish_reason=finish,
            has_reasoning_content=reasoning,
        )
        self.record_turn(tt)
        return tt

    def close(self, summary: dict | None = None):
        self._write({'type': 'episode_end', 'n_turns': len(self.turns), **(summary or {})})
        self._fh.close()
