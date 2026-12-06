"""Build site/index.html + data/arrays.json from a copy of the Claude Radar page.
usage: python3 tools/make_site.py radar_index.html
Run again whenever the Claude version's page code changes (data is kept from data/arrays.json if it exists)."""
import json, os, re, sys
NAMES = ['AMD','NV','GG','MS','AP','MT','IN','MI','HP','HE','LN','CS','AZ','TS','AR','QC','BC']
src = open(sys.argv[1], encoding='utf8').read()

def literal_end(s, i):
    """i points at '[' or '{'; return index just after the matching bracket (string-aware)."""
    depth = 0; q = None; esc = False
    for j in range(i, len(s)):
        c = s[j]
        if q:
            if esc: esc = False
            elif c == '\\': esc = True
            elif c == q: q = None
            continue
        if c in '"\'': q = c
        elif c in '[{': depth += 1
        elif c in ']}':
            depth -= 1
            if depth == 0: return j + 1
    raise ValueError('unbalanced')

data = {}
out = src
for n in NAMES + ['INU']:
    m = re.search(r'var ' + n + r'\s*=\s*', out)
    if not m: raise SystemExit('missing ' + n)
    a = m.end(); b = literal_end(out, a)
    lit = out[a:b]
    try: data[n] = json.loads(lit)
    except Exception: data[n] = json.loads(re.sub(r"'", '"', lit))
    out = out[:a] + 'RAW.' + n + out[b:]
m = re.search(r"var ASOF='(\d{4}-\d{2}-\d{2})';", out)
data['ASOF'] = m.group(1); out = out[:m.start()] + 'var ASOF=RAW.ASOF;' + out[m.end():]
out = out.replace('<script>', '<script src="data.js"></script>\n<script>', 1)
out = out.replace('<title>', '<title>[備用版] ', 1)
os.makedirs('site', exist_ok=True); os.makedirs('data', exist_ok=True)
open('site/index.html', 'w', encoding='utf8').write(out)
if not os.path.exists('data/arrays.json'):
    json.dump(data, open('data/arrays.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)
print('site/index.html', len(out), {k: len(v) for k, v in data.items() if isinstance(v, (list, dict))})
