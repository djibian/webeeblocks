import hashlib, re, shutil, tempfile
from pathlib import Path
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_-]{0,63}', re.ASCII)
def sha(data): return hashlib.sha256(data).hexdigest()
def snapshot(root):
    return {p.relative_to(root).as_posix(): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
def fixture(src, stem, color):
    src.mkdir(parents=True, exist_ok=True)
    (src / f'{stem}.wbt').write_text('#VRML_SIM R2025a utf8\nWorldInfo { }\nViewpoint { position 0 0 4 }\nShape { appearance PBRAppearance { baseColor ' + color + ' } geometry Box { size 1 1 1 } }\n', encoding='utf-8')
    (src / f'.{stem}.wbproj').write_bytes(b'Webots Project File version R2025a\n')
def compose(src, dest, stems):
    stems = tuple(stems)
    if dest.exists() or dest.is_symlink(): raise ValueError('destination existe')
    if not stems or any(type(s) is not str or not NAME.fullmatch(s) for s in stems): raise ValueError('nom invalide')
    if len(set(s.casefold() for s in stems)) != len(stems): raise ValueError('collision')
    pairs = []
    for stem in stems:
        for name in (stem + '.wbt', '.' + stem + '.wbproj'):
            p = src / name
            if not p.is_file() or p.is_symlink(): raise ValueError('source absente/invalide')
            pairs.append((name, p.read_bytes()))
    worlds = dest / 'worlds'
    worlds.mkdir(parents=True)
    for name, data in pairs: (worlds / name).write_bytes(data)
    return worlds
def consume_passive_project(project):
    worlds = project / 'worlds'
    result = {}
    for scene in sorted(worlds.glob('*.wbt')):
        doc = scene.read_text(encoding='utf-8')
        assert doc.startswith('#VRML_SIM R2025a utf8\n')
        assert not re.search(r'\b(Robot|controller|controllerArgs|PROTO|EXTERNPROTO|Supervisor)\b', doc)
        colors = re.findall(r'baseColor ([0-9. ]+)\s*}', doc)
        assert len(colors) == 1 and len(colors[0].split()) == 3
        perspective = worlds / ('.' + scene.stem + '.wbproj')
        assert 'robotWindow:' not in perspective.read_text(encoding='utf-8')
        result[scene.stem] = (colors[0].strip(), sha(scene.read_bytes()), sha(perspective.read_bytes()))
    return result
def refuse(call, untouched):
    before = snapshot(untouched.parent) if untouched.exists() else None
    try: call()
    except ValueError: pass
    else: raise AssertionError('acceptation incorrecte')
    if before is None: assert not untouched.exists()
    else: assert snapshot(untouched.parent) == before
with tempfile.TemporaryDirectory(prefix='1312-passive-') as tmp:
    root = Path(tmp); src = root / 'source'
    colors = {'H':'0.5 0.5 0.5', 'B':'0 0 1', 'A':'1 0 0'}
    for stem, color in colors.items(): fixture(src, stem, color)
    original = snapshot(src)
    for i, bad in enumerate(([], ['A','A'], ['A','a'], ['../A'], ['A/B'], ['A.wbt'], ['missing'])):
        dest = root / f'refused-{i}'
        refuse(lambda b=bad,d=dest: compose(src,d,b), dest)
    existing = root / 'existing'; existing.mkdir(); (existing/'marker').write_bytes(b'KEEP')
    refuse(lambda: compose(src,existing,['A']), existing)
    for stem in colors:
        old = root / f'one-reference-{stem}'
        (old/'worlds').mkdir(parents=True)
        for name in (stem+'.wbt', '.'+stem+'.wbproj'):
            shutil.copyfile(src/name, old/'worlds'/name)
        new = root / f'one-composed-{stem}'
        compose(src,new,[stem]); assert snapshot(old)==snapshot(new)
    project = root/'multi'; compose(src,project,['H','B','A'])
    observed = consume_passive_project(project)
    assert {s:t[0] for s,t in observed.items()} == colors
    assert snapshot(src)==original
    assert snapshot(project)=={'worlds/'+n:h for n,h in original.items()}
    assert len({t[1] for t in observed.values()})==3
    print('PASS composition passive H/B/A, 7 refus, 1 destination existante, 3 inventaires monoscene, sources intactes')
    print(observed)
