#!/usr/bin/env python3
"""Recursively inspect public Places protobufs and create a browsable model graph."""
import argparse
import collections
import json
import pathlib
import re
import urllib.request

ROOTS = ['google/maps/places/v1/places_service.proto', 'google/maps/places/v1/place.proto']
SCALARS = set('double float int32 int64 uint32 uint64 sint32 sint64 fixed32 fixed64 sfixed32 sfixed64 bool string bytes'.split())
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/|[\w]+|[^\s]')


def get(url):
    request = urllib.request.Request(url, headers={'User-Agent':'places-schema-inspector'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def source_url(path, commits):
    if path.startswith('google/protobuf/'):
        return f'https://raw.githubusercontent.com/protocolbuffers/protobuf/{commits["protobuf"]}/src/{path}'
    return f'https://raw.githubusercontent.com/googleapis/googleapis/{commits["googleapis"]}/{path}'


def collect(cache, offline):
    manifest = cache / 'sources.json'
    if offline:
        commits = json.loads(manifest.read_text())['commits']
    else:
        commits = {repo: json.loads(get(f'https://api.github.com/repos/{owner}/{repo}/commits/{branch}'))['sha'] for owner,repo,branch in [('googleapis','googleapis','master'),('protocolbuffers','protobuf','main')]}
    files = {}
    sources = {}
    queue = collections.deque(ROOTS)
    while queue:
        path = queue.popleft()
        if path in files:
            continue
        url = source_url(path, commits)
        location = cache / path
        if offline:
            content = location.read_text()
        else:
            content = get(url).decode()
            location.parent.mkdir(parents=True, exist_ok=True)
            location.write_text(content)
        model = parse(content, path)
        files[path] = model
        sources[path] = url
        queue.extend(model['imports'])
    if not offline:
        manifest.write_text(json.dumps({'commits':commits,'sources':sources},indent=2))
    return files, commits, sources


def parse(source, path):
    tokens = [t for t in TOKEN.findall(source) if not t.startswith(('//','/*'))]
    package = ''
    imports = []
    nodes = {}
    for i,t in enumerate(tokens):
        if t == 'package':
            package = ''.join(tokens[i+1:tokens.index(';',i+1)])
            break
    scopes = []
    statement = []
    square = paren = option_brace = 0

    def active():
        return next((n for kind,n in reversed(scopes) if kind in ('message','enum','service')), None)

    def record(parts):
        if not parts:
            return
        if parts[0] == 'import':
            imports.append(parts[-1].strip('"'))
            return
        name = active()
        if name is None or scopes[-1][0] not in ('message','enum','oneof','service'):
            return
        node = nodes[name]
        # Discard options from the field declaration; preserve all type and tag details.
        text = ''.join(parts[:parts.index('[')] if '[' in parts else parts)
        if node['kind'] == 'enum':
            m = re.fullmatch(r'(\w+)=(-?\d+)', text)
            if m:
                node['fields'].append({'name':m[1],'number':int(m[2]),'type':'enum','label':''})
            return
        match = re.fullmatch(r'(?:(repeated|optional|required) )?(.+?) (\w+) = (\d+)', ' '.join(parts[:parts.index('[')] if '[' in parts else parts))
        if node['kind'] == 'message' and match and parts[0] not in ('option','reserved','extensions'):
            field_type = match[2].replace(' ','')
            oneof = scopes[-1][1] if scopes[-1][0] == 'oneof' else None
            node['fields'].append({'name':match[3],'number':int(match[4]),'type':field_type,'label':match[1] or '', 'oneof':oneof})

    def rpc(parts):
        name = active()
        if name is None or nodes[name]['kind'] != 'service':
            return
        m = re.fullmatch(r'rpc (\w+) \( (.*?) \) returns \( (.*?) \)', ' '.join(parts))
        if m:
            nodes[name]['rpcs'].append({'name':m[1],'request':m[2].replace(' ',''),'response':m[3].replace(' ','')})

    for token in tokens:
        if token == '[': square += 1
        elif token == ']': square -= 1
        elif token == '(': paren += 1
        elif token == ')': paren -= 1
        if square or paren or option_brace:
            if token == '{': option_brace += 1
            elif token == '}': option_brace -= 1
            statement.append(token)
            continue
        if token == '{':
            kind = statement[0] if statement else ''
            if kind in ('message','enum','service') and len(statement) == 2:
                parent = active() or package
                name = f'{parent}.{statement[1]}' if parent else statement[1]
                nodes[name] = {'name':name,'kind':kind,'file':path,'fields':[],'rpcs':[]}
                scopes.append((kind,name))
            elif kind in ('oneof','extend'):
                scopes.append((kind,statement[1]))
            elif kind == 'rpc':
                rpc(statement)
                scopes.append(('rpc',''))
            elif kind == 'option':
                option_brace = 1
                statement.append(token)
                continue
            else:
                scopes.append(('other',''))
            statement=[]
        elif token == '}':
            if scopes: scopes.pop()
            statement=[]
        elif token == ';':
            if statement and statement[0]=='rpc': rpc(statement)
            else: record(statement)
            statement=[]
        else:
            statement.append(token)
    return {'package':package,'imports':sorted(set(imports)),'nodes':nodes}


def resolve(raw, owner, nodes):
    if raw.startswith('map<'):
        raw = raw[4:-1].split(',')[-1]
    if raw in SCALARS or raw == 'enum':
        return None
    if raw.startswith('.'):
        return raw[1:] if raw[1:] in nodes else None
    parts = owner.split('.')
    for i in range(len(parts), -1, -1):
        candidate = '.'.join(parts[:i]+[raw])
        if candidate in nodes:
            return candidate
    return None


def build(files, commits, sources):
    nodes = {name:node for f in files.values() for name,node in f['nodes'].items()}
    edges=[]
    unresolved=[]
    for name,node in nodes.items():
        references=[(f['type'], f['name']) for f in node['fields']]
        references += [(r[k],r['name']+' '+k) for r in node['rpcs'] for k in ('request','response')]
        for raw,label in references:
            target=resolve(raw,name,nodes)
            if target:
                edges.append({'from':name,'to':target,'label':label})
            elif raw not in SCALARS and raw!='enum' and not (raw.startswith('map<') and raw[4:-1].split(',')[-1] in SCALARS):
                unresolved.append({'owner':name,'type':raw,'field':label})
    return {'commits':commits,'sources':sources,'files':{p:{'imports':f['imports'],'package':f['package'],'types':sorted(f['nodes'])} for p,f in files.items()},'nodes':nodes,'edges':edges,'unresolved':unresolved,'roots':ROOTS}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=pathlib.Path,default=pathlib.Path('recursive-cache'))
    parser.add_argument('--output',type=pathlib.Path,default=pathlib.Path('model.json'))
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--html',type=pathlib.Path,help='Write standalone interactive HTML viewer')
    args=parser.parse_args()
    args.cache.mkdir(parents=True,exist_ok=True)
    model=build(*collect(args.cache,args.offline))
    serialized = json.dumps(model, ensure_ascii=False, indent=2)
    args.output.write_text(serialized)
    if args.html:
        template = pathlib.Path(__file__).with_name('model_viewer_template.html').read_text()
        args.html.write_text(template.replace('__MODEL_JSON__', serialized.replace('<', r'\u003c')))
    print(f'{len(model["files"])} files, {len(model["nodes"])} types, {len(model["edges"])} references, {len(model["unresolved"])} unresolved')

if __name__=='__main__':
    main()
