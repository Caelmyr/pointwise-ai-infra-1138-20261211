"""Terminal client for TileLoom and renderer process launcher."""

import argparse
import json
import sys
from pathlib import Path

from .contracts import Invalid, encode
from .dispatch import READS, WRITES, apply
from .fieldkit import bench, exercise, replay
from .httpd import serve
from .storage import CacheDesk


def parser():
    root = argparse.ArgumentParser(prog='tileloom', description='Map tile maintenance and inspection')
    root.add_argument('--db', default='tileloom.sqlite3', help='path to the renderer ledger')
    commands = root.add_subparsers(dest='command', required=True)
    for name in sorted(set(READS) | set(WRITES)):
        current = commands.add_parser(name)
        source = current.add_mutually_exclusive_group(required=True)
        source.add_argument('--json', help='JSON object for this command')
        source.add_argument('--file', type=Path, help='read the JSON object from disk')
    host = commands.add_parser('serve')
    host.add_argument('--host', default='127.0.0.1')
    host.add_argument('--port', type=int, default=23251)
    trial = commands.add_parser('bench')
    trial.add_argument('--iterations', type=int, default=1000)
    commands.add_parser('demo')
    commands.add_parser('fault-replay')
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == 'demo':
            result = exercise()
        elif args.command == 'bench':
            result = bench(args.iterations)
        elif args.command == 'fault-replay':
            result = replay()
        elif args.command == 'serve':
            serve(CacheDesk(args.db), args.host, args.port)
            return 0
        else:
            raw = args.file.read_text(encoding='utf-8') if args.file else args.json
            result = apply(CacheDesk(args.db), args.command, json.loads(raw))
    except (Invalid, UnicodeError, json.JSONDecodeError, OSError) as exc:
        payload = {'error': str(exc), 'status': getattr(exc, 'status', 400)}
        details = getattr(exc, 'details', None)
        if details is not None:
            payload['details'] = details
        print(encode(payload), file=sys.stderr)
        return 1
    print(encode(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
