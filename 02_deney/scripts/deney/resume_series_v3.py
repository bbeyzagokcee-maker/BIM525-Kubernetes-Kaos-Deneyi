#!/usr/bin/env python3
"""Resume a batch with bounded read-only kubectl retries and failed-run retries.
Place next to run_experiment.py in scripts/deney/. Python 3.10+.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
K = ['kubectl', '--context', 'kind-sre-lab', '-n', 'sock-shop']
READ_ATTEMPTS = 3
REQUEST_TIMEOUT = 12
PROCESS_TIMEOUT = 18
TRANSIENT = re.compile(r'i/o timeout|timed out|context deadline exceeded|connection refused|connection reset|connection closed|unexpected EOF|TLS handshake timeout|server is currently unable|service unavailable|too many requests|client connection lost|unable to connect to the server|the server was unable to return a response in the time allotted', re.I)
DROPPED = re.compile(r'Incomplete observation or dropped iterations: baseline=(\d+), post=(\d+), dropped=(\d+)')


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def append(path, record):
    with path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False) + '\n')


def retryable(m):
    if m.get('status') != 'failed' or m.get('cleanup_error'):
        return False
    err = m.get('error', '')
    if err.startswith('Transient kubectl read failed:'):
        return True
    if err.startswith("Command '['kubectl',") and 'timed out after' in err and ("'get'" in err or "'logs'" in err):
        return True
    match = DROPPED.fullmatch(err)
    if match:
        baseline, post, dropped = map(int, match.groups())
        return dropped > 0 and baseline >= 4275 and post >= 12825
    return False


def read_policy(runner):
    original = runner.cmd

    def cmd(d, args, check=True, timeout=45):
        # Never automatically replay create, delete, patch, apply, rollout, etc.
        if args[:len(K)] != K or len(args) <= len(K) or args[len(K)] not in ('get', 'logs'):
            return original(d, args, check=check, timeout=timeout)
        argv = args[:len(K)] + [f'--request-timeout={REQUEST_TIMEOUT}s'] + args[len(K):]
        for attempt in range(1, READ_ATTEMPTS + 1):
            start = stamp()
            record = dict(start=start, argv=argv, read_attempt=attempt)
            transient = False
            try:
                p = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True, timeout=PROCESS_TIMEOUT)
                record.update(end=stamp(), rc=p.returncode, stdout=p.stdout, stderr=p.stderr)
                append(d/'commands.jsonl', record)
                if p.returncode == 0:
                    return p.stdout
                transient = bool(TRANSIENT.search(p.stderr or ''))
                if not transient:
                    if check:
                        raise RuntimeError(f'Command failed: {args}; see commands.jsonl')
                    return None
            except subprocess.TimeoutExpired as e:
                transient = True
                record.update(end=stamp(), error=str(e))
                for field, val in [('stdout', e.stdout), ('stderr', e.stderr)]:
                    if val is not None:
                        record[field] = val.decode(errors='replace') if isinstance(val, bytes) else val
                append(d/'commands.jsonl', record)
            if transient:
                runner.note(d, 'kubectl_read_retry' if attempt < READ_ATTEMPTS else 'kubectl_read_exhausted', attempt=attempt, argv=argv)
                if attempt < READ_ATTEMPTS:
                    time.sleep(attempt * 2)
        if check:
            raise RuntimeError(f'Transient kubectl read failed: {args}; see commands.jsonl')
        return None
    return cmd


def child(batch):
    import run_experiment as runner
    runner.cmd = read_policy(runner)
    sys.argv = [str(ROOT/'scripts'/'deney'/'run_experiment.py'), '--batch', batch, '--resume']
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    runner.main()  # Original source-hash, plan, cleanup and validity checks remain active.


def preflight(batch):
    for attempt in range(1, 4):
        try:
            ready = subprocess.run(K + ['--request-timeout=10s', 'get', '--raw=/readyz'], capture_output=True, text=True, timeout=15, cwd=ROOT)
            active = subprocess.run(K + ['--request-timeout=10s', 'get', 'podchaos,chaosengine', '-o', 'name'], capture_output=True, text=True, timeout=15, cwd=ROOT)
            append(batch/'resume-health.jsonl', dict(time=stamp(), attempt=attempt, ready_rc=ready.returncode, ready=ready.stdout, ready_error=ready.stderr, active_rc=active.returncode, active=active.stdout, active_error=active.stderr))
            if active.returncode == 0 and active.stdout.strip():
                print('Active chaos resources exist; stop and inspect. No automatic deletion.', flush=True)
                return False
            if ready.returncode == 0 and ready.stdout.strip() == 'ok' and active.returncode == 0:
                return True
        except subprocess.TimeoutExpired as e:
            append(batch/'resume-health.jsonl', dict(time=stamp(), attempt=attempt, error=str(e)))
        if attempt < 3:
            time.sleep(15)
    print('Kubernetes API not healthy. Stop.', flush=True)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch', default='series-180-v2')
    ap.add_argument('--max-retries', type=int, default=3)
    ap.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    args = ap.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', args.batch) or args.max_retries < 0:
        ap.error('Invalid batch or max-retries')
    if args.child:
        child(args.batch)
        return 0
    batch = ROOT/'data'/'ham'/'series'/args.batch
    results = batch/'results.jsonl'
    if not all(x.is_file() for x in (batch/'plan.json', batch/'source-hashes.json', results)):
        ap.error('Existing batch with plan, hashes and results required')
    append(batch/'resume-policy.jsonl', dict(time=stamp(), version='v3', helper_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), read_attempts=READ_ATTEMPTS, request_timeout_s=REQUEST_TIMEOUT, process_timeout_s=PROCESS_TIMEOUT, measurement_rules='unchanged', max_run_retries_per_invocation=args.max_retries))
    retries = collections.Counter()
    while True:
        if not preflight(batch):
            return 1
        before = results.stat().st_size
        rc = subprocess.call([sys.executable, '-u', str(Path(__file__).resolve()), '--batch', args.batch, '--child'], cwd=ROOT)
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
        append(batch/'retries.jsonl', dict(time=stamp(), index=idx, failed_run_id=last['run_id'], error=last['error'], retry=retries[idx], max_retries=args.max_retries, cooldown_s=60, policy='v3'))
        print(f'Run {idx}: retry {retries[idx]}/{args.max_retries} after 60s; failed data retained.', flush=True)
        time.sleep(60)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
