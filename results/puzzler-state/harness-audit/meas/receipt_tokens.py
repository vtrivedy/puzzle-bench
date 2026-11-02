"""Token cost of the per-call episode clock receipt and NativeAgent's per-request 'Run clock' text (CPU).
  venv/bin/python -I meas/receipt_tokens.py"""
import json
from pathlib import Path
from transformers import AutoTokenizer
HERE = Path(__file__).resolve().parent
tok = AutoTokenizer.from_pretrained(HERE / 'hf/Qwen3.5-9B')
n = lambda s: len(tok(s, add_special_tokens=False)['input_ids'])
ep = json.loads((HERE / 'episodes/match-market-flat/cap24.json').read_text())
receipts = [p['text'] for s in ep['steps'] for p in s['content'] if p['type'] == 'text' and p['text'].startswith('{"episode"')]
others = [p['text'] for s in ep['steps'] for p in s['content'] if p['type'] == 'text' and not p['text'].startswith('{"episode"')]
print('episode receipts per call: n=%d mean_tokens=%.1f total=%d' % (len(receipts), sum(map(n, receipts)) / len(receipts), sum(map(n, receipts))))
print('other env text per call: total=%d' % sum(map(n, others)))
clock = json.loads(receipts[3])['episode']['clock']
run_clock = 'Run clock: ' + json.dumps({**clock, 'elapsed_sec': 123.456, 'remaining_sec': 3476.544})
print('NativeAgent append_clock per request tokens:', n(run_clock), repr(run_clock[:120]))
