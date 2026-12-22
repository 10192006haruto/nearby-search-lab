#!/usr/bin/env python3
"""Inspect public Places protobuf revision history using only Python stdlib."""
import argparse
import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

BASE = 'https://raw.githubusercontent.com/googleapis/googleapis'
API = 'https://api.github.com/repos/googleapis/googleapis/commits'
PREFIX = 'google/maps/places/v1/'
FILES = ('places_service.proto', 'place.proto')


def get(url):
    with urlopen(Request(url, headers={'User-Agent': 'places-schema-inspector'}), timeout=30) as response:
        return response.read()


def history(cache, filename, offline):
    metadata = cache / (filename + '.json')
    if not offline:
        commits = []
        page = 1
        while True:
            batch = json.loads(get(f'{API}?path={PREFIX}{filename}&per_page=100&page={page}'))
            commits.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        metadata.write_text(json.dumps(commits, indent=2))
    commits = json.loads(metadata.read_text())
    for commit in reversed(commits):
        sha = commit['sha']
        path = cache / sha / filename
        if not path.exists():
            if offline:
                raise FileNotFoundError(path)
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(get(f'{BASE}/{sha}/{PREFIX}{filename}'))
        yield commit, parse(path.read_text())


def parse(source):
    # Tokenize strings before comments so URL literals remain intact.
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/|[A-Za-z_][\w.]*|-?\d+|[^\s]', source)
    tokens = [t for t in tokens if not t.startswith(('//', '/*'))]
    scope, statement, fields, rpcs, dependencies, messages = [], [], {}, {}, set(), set()
    for token in tokens:
        if token == '{':
            kind, name = (statement[:2] if len(statement) >= 2 else ('', ''))
            if kind in ('message', 'enum', 'service'):
                scope.append((kind, name))
                if kind == 'message':
                    messages.add('.'.join(n for k,n in scope if k == 'message'))
            elif kind == 'oneof':
                scope.append(('oneof', name))
            elif kind == 'rpc':
                match = re.match(r'rpc (\w+) \( (\S+) \) returns \( (\S+) \)', ' '.join(statement))
                if match:
                    rpcs[match[1]] = {'request': match[2], 'response': match[3]}
                scope.append(('', ''))
            else:
                scope.append(('', ''))
            statement = []
        elif token == '}':
            if scope:
                scope.pop()
            statement = []
        elif token == ';':
            text = ' '.join(statement)
            if statement and statement[0] == 'import':
                dependencies.add(statement[-1].strip('"'))
            active = [(k,n) for k,n in scope if k in ('message','enum')]
            if active and scope and scope[-1][0] in ('message','enum','oneof'):
                prefix = '.'.join(n for _,n in active)
                if active[-1][0] == 'enum':
                    match = re.match(r'^(\w+) = (-?\d+)(?: |$)', text)
                    if match:
                        fields[f'{prefix}:{match[2]}'] = {'name':match[1], 'type':'enum', 'label':''}
                else:
                    match = re.match(r'^(?:(repeated|optional|required) )?([\w.]+) (\w+) = (\d+)(?: |$)', text)
                    if match:
                        fields[f'{prefix}:{match[4]}'] = {'name':match[3], 'type':match[2], 'label':match[1] or ''}
            statement = []
        else:
            statement.append(token)
    return {'fields':fields, 'rpcs':rpcs, 'imports':sorted(dependencies), 'messages':sorted(messages)}


def compare(old, new):
    return {kind: {'added': {k:v for k,v in new[kind].items() if k not in old[kind]},
                   'removed': {k:v for k,v in old[kind].items() if k not in new[kind]},
                   'changed': {k:{'before':old[kind][k], 'after':v} for k,v in new[kind].items() if k in old[kind] and old[kind][k]!=v}}
            for kind in ('fields','rpcs')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=Path('schema-cache'))
    parser.add_argument('--output', type=Path, default=Path('analysis.json'))
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    result = {}
    for filename in FILES:
        revisions = []
        previous = {'fields':{}, 'rpcs':{}, 'imports':[], 'messages':[]}
        for commit, schema in history(args.cache, filename, args.offline):
            delta = compare(previous, schema)
            revisions.append({'sha':commit['sha'], 'date':commit['commit']['author']['date'], 'subject':commit['commit']['message'].splitlines()[0], 'delta':delta, 'imports_added':sorted(set(schema['imports'])-set(previous['imports'])), 'imports_removed':sorted(set(previous['imports'])-set(schema['imports']))})
            previous = schema
        result[filename] = {'revisions':revisions, 'latest':previous}
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    for name, item in result.items():
        print(f'{name}: {len(item["revisions"])} revisions, {len(item["latest"]["fields"])} numbered definitions, {len(item["latest"]["messages"])} messages')

if __name__ == '__main__':
    main()
