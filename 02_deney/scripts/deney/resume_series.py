#!/usr/bin/env python3
"""Resume a recorded batch; retry only failed measurement validation, bounded per slot."""
import argparse
import collections
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATTERN = re.compile(r'Incomplete observation or dropped iterations: baseline=(\d+), post=(\d+), dropped=(\d+)')

def retryable(m):
    match = PATTERN.fullmatch(m.get('error', ''))
    if m.get('status') != 'failed' or m.get('cleanup_error') or not match:
        return False
    baseline, post, dropped = map(int, match.groups())
    return dropped > 0 and baseline >= 4275 and post >= 12825

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', default='series-180')
    ap.add_argument('--max-retries', type=int, default=3)
    args = ap.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.batch) or args.max_retries < 0:
        ap.error('Invalid batch or max-retries')
    batch = ROOT / 'data' / 'ham' / 'series' / args.batch
    results = batch / 'results.jsonl'
    if not (batch / 'plan.json').is_file() or not results.is_file():
        ap.error('Existing batch and results required')
    retries = collections.Counter()
    while True:
        before = results.stat().st_size
        rc = subprocess.call([sys.executable, '-u', str(ROOT / 'scripts' / 'deney' / 'run_experiment.py'), '--batch', args.batch, '--resume'], cwd=ROOT)
        if rc == 0:
            print('Batch complete.', flush=True)
            return 0
        if rc != 1 or results.stat().st_size <= before:
            print('No new failed experiment, or interrupted process. Stop.', flush=True)
            return rc
        with results.open() as f:
            last = json.loads(collections.deque(f, maxlen=1)[0])
        if not retryable(last):
            print('Non-retryable failure; inspect meta.json and error.log.', flush=True)
            return rc
        idx = last['index']
        retries[idx] += 1
        if retries[idx] > args.max_retries:
            print(f'Run {idx}: retry limit reached. Stop.', flush=True)
            return rc
        record = dict(time=dt.datetime.now(dt.timezone.utc).isoformat(), index=idx, failed_run_id=last['run_id'], error=last['error'], retry=retries[idx], max_retries=args.max_retries, cooldown_s=60)
        with (batch / 'retries.jsonl').open('a') as f:
            f.write(json.dumps(record) + '\n')
        print(f'Run {idx}: retry {retries[idx]}/{args.max_retries} after 60s; failed data retained.', flush=True)
        time.sleep(60)

if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
