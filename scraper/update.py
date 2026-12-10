"""Weekly backup refresh for Taiwan Tech Careers Radar (GitHub version).

Reads data/arrays.json (+ site/desc.json, site/history.json, site/dell.json), fetches each
company's public job board, merges, and writes everything back plus site/data.js.
A company whose fetch fails keeps last week's data and is not stamped in history.upd,
so the page shows its "not updated for 8+ days" warning. A report goes to data/last_run.json.
"""
import datetime as dt
import html
import json
import re
import sys
import time
import traceback

import requests

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
      'Accept-Language': 'en-US,en;q=0.9'}
TODAY = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).strftime('%Y-%m-%d')
S = requests.Session(); S.headers.update(UA)
DEBUG = {}
KEEP_LOC = re.compile(r'taipei|new taipei|remote.{0,20}(taiwan|twn)|taiwan.{0,10}remote|台北|新北', re.I)
INTERN = re.compile(r'\b(intern|internship|co-?op)\b', re.I)


# ---------- text helpers ----------
def html2text(h):
    """HTML -> page format: plain lines, '§Heading' for headings, '• ' for list items."""
    if not h:
        return ''
    h = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', h)
    h = re.sub(r'(?i)<br\s*/?>', '\n', h)
    h = re.sub(r'(?i)<li[^>]*>', '\n• ', h)
    h = re.sub(r'(?is)<h[1-6][^>]*>(.*?)</h[1-6]>', lambda m: '\n§' + re.sub('<[^>]+>', '', m.group(1)).strip() + '\n', h)
    h = re.sub(r'(?is)<p[^>]*>\s*<(strong|b)>(.*?)</\1>\s*:?\s*</p>', lambda m: '\n§' + re.sub('<[^>]+>', '', m.group(2)).strip().rstrip(':') + '\n', h)
    h = re.sub(r'(?i)</(p|div|ul|ol|tr|h\d)>', '\n', h)
    h = re.sub(r'<[^>]+>', '', h)
    h = html.unescape(h).replace('\xa0', ' ')
    lines = [re.sub(r'[ \t]+', ' ', l).strip() for l in h.split('\n')]
    out = []
    for l in lines:
        if not l or l == '•':
            continue
        if re.fullmatch(r'[A-Z][A-Za-z /&,\'-]{2,60}:', l):  # "Qualifications:" style headings
            l = '§' + l[:-1]
        out.append(l)
    return '\n'.join(out)


def summary(text):
    for l in text.split('\n'):
        if not l.startswith(('§', '•')) and len(l) > 40:
            m = re.match(r'(.{40,260}?[.!?])(\s|$)', l)
            return (m.group(1) if m else l[:220]).strip()
    return ''


def iso(d):
    if not d:
        return ''
    if isinstance(d, (int, float)):
        return dt.datetime.fromtimestamp(d / 1000 if d > 1e11 else d, dt.timezone.utc).strftime('%Y-%m-%d')
    d = str(d)
    m = re.match(r'(\d{4}-\d{2}-\d{2})', d)
    if m:
        return m.group(1)
    for f in ('%B %d, %Y', '%b %d, %Y', '%d %B %Y'):
        try:
            return dt.datetime.strptime(d.strip(), f).strftime('%Y-%m-%d')
        except ValueError:
            pass
    m = re.search(r'Posted (\d+)\+? Days? Ago', d, re.I)
    if m:
        return (dt.date.fromisoformat(TODAY) - dt.timedelta(days=int(m.group(1)))).isoformat()
    if re.search(r'Posted (Today|Yesterday)', d, re.I):
        return (dt.date.fromisoformat(TODAY) - dt.timedelta(days=0 if 'oday' in d else 1)).isoformat()
    return ''


def keep(title, loc):
    return bool(KEEP_LOC.search(loc or '')) and not INTERN.search(title or '')


# ---------- fetchers: each returns list of dicts {id,t,l,d,dept,desc,url,sal,pid} ----------
def workday(host, tenant, site, strip_jr=False):
    base = f'https://{host}/wday/cxs/{tenant}/{site}'
    hdr = {'Accept': 'application/json', 'Content-Type': 'application/json', 'Origin': f'https://{host}', 'Referer': f'https://{host}/en-US/{site}'}
    try:
        S.get(f'https://{host}/en-US/{site}', timeout=30)
    except requests.RequestException:
        pass
    seen, out, off = set(), [], 0
    while True:
        for attempt in range(2):
            r = S.post(base + '/jobs', json={'appliedFacets': {}, 'limit': 20, 'offset': off, 'searchText': 'Taipei'}, headers=hdr, timeout=30)
            if r.status_code != 429:
                break
            time.sleep(10)
        r.raise_for_status(); j = r.json(); posts = j.get('jobPostings') or []
        for p in posts:
            if p.get('externalPath') in seen:
                continue
            seen.add(p.get('externalPath'))
            d = S.get(base + p['externalPath'], headers=hdr, timeout=30).json().get('jobPostingInfo', {})
            locs = '; '.join([d.get('location') or p.get('locationsText') or ''] + (d.get('additionalLocations') or []))
            if not keep(d.get('title') or p.get('title'), locs):
                continue
            rid = d.get('jobReqId') or (p.get('bulletFields') or [''])[0]
            if strip_jr:
                rid = re.sub(r'^JR', '', rid)
            out.append({'id': rid, 't': d.get('title') or p.get('title'), 'l': locs, 'd': iso(d.get('startDate') or p.get('postedOn')),
                        'dept': '', 'desc': html2text(d.get('jobDescription')),
                        'url': f'https://{host}/en-US/{site}' + p['externalPath']})
            time.sleep(0.3)
        off += 20
        if off >= (j.get('total') or 0) or not posts or off > 400:
            break
    return out


def eightfold(host, domain, location='Taiwan', id_is_pid=False):
    S.get(f'https://{host}/careers', timeout=30)
    out, start = [], 0
    while True:
        j = S.get(f'https://{host}/api/pcsx/search', params={'domain': domain, 'query': '', 'location': location, 'start': start, 'num': 10}, timeout=30).json()
        pos = (j.get('data') or {}).get('positions') or []
        if start == 0:
            DEBUG[host] = {'keys': list(j.keys())[:10], 'count': (j.get('data') or {}).get('count'), 'locs': [p.get('locations') for p in pos[:5]]}
        for p in pos:
            locs = '; '.join(p.get('locations') or p.get('standardizedLocations') or [])
            if not keep(p.get('name'), locs):
                continue
            dd = S.get(f'https://{host}/api/pcsx/position_details', params={'position_id': p['id'], 'domain': domain}, timeout=30).json().get('data') or {}
            out.append({'id': str(p['id'] if id_is_pid else (p.get('displayJobId') or p['id'])), 'pid': str(p['id']), 't': p.get('name'), 'l': locs, 'd': iso(p.get('postedTs')),
                        'dept': p.get('department') or '', 'desc': html2text(dd.get('jobDescription') or ''),
                        'url': f'https://{host}/careers/job/{p["id"]}'})
            time.sleep(0.3)
        start += 10
        if not pos or start >= ((j.get('data') or {}).get('count') or 0) or start > 900:
            break
    return out


def amazon():
    out, off = [], 0
    while True:
        j = S.get('https://www.amazon.jobs/en/search.json', params={'normalized_country_code[]': 'TWN', 'result_limit': 100, 'offset': off}, timeout=30).json()
        jobs = j.get('jobs') or []
        for x in jobs:
            loc = x.get('normalized_location') or x.get('location') or ''
            if not keep(x.get('title'), loc + ' ' + (x.get('city') or '')):
                continue
            desc = '\n'.join(filter(None, [html2text(x.get('description')), '§Basic Qualifications\n' + html2text(x.get('basic_qualifications')) if x.get('basic_qualifications') else '',
                                           '§Preferred Qualifications\n' + html2text(x.get('preferred_qualifications')) if x.get('preferred_qualifications') else '']))
            out.append({'id': str(x.get('id_icims')), 't': x.get('title'), 'l': loc, 'd': iso(x.get('posted_date')), 'dept': x.get('job_category') or '',
                        'desc': desc, 'url': 'https://www.amazon.jobs' + (x.get('job_path') or '')})
        off += 100
        if not jobs or off >= (j.get('hits') or 0):
            break
    return out


def amd():
    out, page = [], 1
    while True:
        j = S.get('https://careers.amd.com/api/jobs', params={'location': 'Taiwan', 'page': page, 'limit': 100, 'sortBy': 'posted_date', 'descending': 'true'}, timeout=30).json()
        jobs = j.get('jobs') or []
        for w in jobs:
            x = w.get('data') or w
            loc = '; '.join(filter(None, [x.get('full_location') or x.get('location_name') or x.get('city') or ''] + [a.get('location_name', '') if isinstance(a, dict) else str(a) for a in (x.get('additional_locations') or [])]))
            if not keep(x.get('title'), loc):
                continue
            sal = ''
            try:
                a, b = int(float(x.get('tags2'))), int(float(x.get('tags3')))
                sal = f'{a:,} ~ {b:,}'
            except (TypeError, ValueError):
                pass
            out.append({'id': str(x.get('req_id') or x.get('slug')), 't': x.get('title'), 'l': 'Taipei', 'd': iso(x.get('posted_date')),
                        'dept': x.get('category', [''])[0] if isinstance(x.get('category'), list) else (x.get('category') or ''), 'desc': html2text(x.get('description')), 'sal': sal})
        page += 1
        if not jobs or len(out) >= (j.get('totalCount') or 0) or page > 10:
            break
    return out


def dell():
    base = 'https://enterpriseplatform.dell.com/hcmRestApi/resources/latest'
    out, seen = [], set()
    allreqs = []
    for kw in ('Taiwan', 'Taipei'):
        off = 0
        while True:
            j = S.get(f'{base}/recruitingCEJobRequisitions', params={'onlyData': 'true', 'expand': 'requisitionList.secondaryLocations',
                      'finder': f'findReqs;siteNumber=CX_1,keyword={kw},limit=100,offset={off},sortBy=POSTING_DATES_DESC'}, timeout=30).json()
            it = (j.get('items') or [{}])[0]; reqs = it.get('requisitionList') or []
            for x in reqs:
                if x['Id'] not in seen:
                    seen.add(x['Id']); allreqs.append(x)
            off += 100
            if not reqs or off >= (it.get('TotalJobsCount') or 0):
                break
    DEBUG['dell_found'] = len(allreqs)
    # Some 'Internal and External' roles don't show up in the public keyword search but their public job page works:
    # check every id we have seen before and keep the ones whose public detail page still answers.
    try:
        known = set(json.load(open('data/dell_known_ids.json')))
    except (OSError, ValueError):
        known = set()
    extra = []
    for i in sorted(known - seen):
        d = (S.get(f'{base}/recruitingCEJobRequisitionDetails', params={'expand': 'all', 'onlyData': 'true', 'finder': f'ById;Id="{i}",siteNumber=CX_1'}, timeout=30).json().get('items') or [{}])[0]
        if d.get('Title'):
            extra.append({'Id': i, 'Title': d['Title'], 'PrimaryLocation': d.get('PrimaryLocation') or '', 'PrimaryLocationCountry': d.get('PrimaryLocationCountry'),
                          'PostedDate': d.get('ExternalPostedStartDate'), 'JobFunction': d.get('JobFunction') or d.get('Category') or ''})
        time.sleep(0.3)
    DEBUG['dell_by_id'] = len(extra)
    allreqs += extra
    if True:
        for x in allreqs:
            loc = x.get('PrimaryLocation') or ''
            if x.get('PrimaryLocationCountry') not in ('TW', None) and 'taiwan' not in loc.lower():
                continue
            if INTERN.search(x.get('Title') or ''):
                continue
            d = (S.get(f'{base}/recruitingCEJobRequisitionDetails', params={'expand': 'all', 'onlyData': 'true', 'finder': f'ById;Id="{x["Id"]}",siteNumber=CX_1'}, timeout=30).json().get('items') or [{}])[0]
            parts = [html2text(d.get('ExternalDescriptionStr'))]
            if d.get('ExternalResponsibilitiesStr'):
                parts.append('§Responsibilities\n' + html2text(d['ExternalResponsibilitiesStr']))
            if d.get('ExternalQualificationsStr'):
                parts.append('§Qualifications\n' + html2text(d['ExternalQualificationsStr']))
            txt = '\n'.join(p for p in parts if p)
            low = txt.lower()
            isg = bool(re.search(r'\bisg\b|infrastructure solutions group', low)); csg = bool(re.search(r'\bcsg\b|client solutions group|client product group', low))
            out.append({'id': str(x['Id']), 't': x.get('Title'), 'l': 'New Taipei' if 'new taipei' in loc.lower() else 'Taipei', 'd': iso(x.get('PostedDate')),
                        'dept': x.get('JobFunction') or '', 'desc': txt, 'sg': 'ISG' if isg and not csg else 'CSG' if csg and not isg else ''})
            time.sleep(0.3)
    try:
        json.dump(sorted(known | {o['id'] for o in out}), open('data/dell_known_ids.json', 'w'))
    except OSError:
        pass
    return out


def tesla():
    host = 'https://hire-r1.mokahr.com'
    out, off = [], 0
    while True:
        j = S.post(host + '/api/outer/ats-apply/website/jobs', json={'orgId': 'tesla', 'siteId': 100004099, 'limit': 50, 'offset': off, 'keyword': '', 'site': 'social-recruitment'}, timeout=30).json()
        data = j.get('data') or {}
        jobs = data.get('jobs') if isinstance(data, dict) else data
        jobs = jobs or []
        for x in jobs:
            locs = x.get('locations') or []
            ok = any((l.get('province') or l.get('provinceName') or '').startswith('台湾') and (l.get('city') or l.get('cityName') or '') in ('台北市', '新北市') for l in locs if isinstance(l, dict))
            if not ok or INTERN.search(x.get('title') or ''):
                continue
            d = S.post(host + '/api/outer/ats-apply/website/job', json={'orgId': 'tesla', 'siteId': 100004099, 'jobId': x.get('id')}, timeout=30).json().get('data') or {}
            out.append({'id': x.get('mjCode') or str(x.get('id')), 't': x.get('title'), 'l': 'Taipei City, Taiwan', 'd': iso(x.get('publishedAt') or x.get('openedAt')),
                        'dept': (x.get('zhineng') or {}).get('name', '') if isinstance(x.get('zhineng'), dict) else '', 'desc': html2text(d.get('jobDescription')),
                        'url': f'{host}/social-recruitment/tesla/100004099#/job/{x.get("id")}'})
        off += 50
        total = data.get('total') if isinstance(data, dict) else None
        if not jobs or (total is not None and off >= total) or off > 1000:
            break
    return out


def arm():
    out, seen = [], set()
    for kw, page in [(k, p) for k in ('Taipei', 'Taiwan') for p in (1, 2, 3)]:
        h = S.get('https://careers.arm.com/search-jobs/' + kw, params={'p': page}, timeout=30).text
        links = set(re.findall(r'href="(/job/[^"]+)"', h))
        DEBUG.setdefault('arm', []).append(len(links))
        for path in links - seen:
            seen.add(path)
            ph = S.get('https://careers.arm.com' + path, timeout=30).text
            for blk in re.findall(r'(?s)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', ph):
                try:
                    jp = json.loads(blk)
                except ValueError:
                    continue
                if not isinstance(jp, dict) or jp.get('@type') != 'JobPosting':
                    continue
                locs = jp.get('jobLocation') or []
                locs = locs if isinstance(locs, list) else [locs]
                ltxt = '; '.join(((l.get('address') or {}).get('addressLocality') or '') for l in locs if isinstance(l, dict))
                if not keep(jp.get('title'), ltxt):
                    DEBUG['arm_skip'] = DEBUG.get('arm_skip', 0) + 1
                    continue
                txt = html2text(jp.get('description'))
                txt = re.split(r'§(Our 10x Mindset|Use of AI|Accommodations|Hybrid Working|Equal Opportunities)', txt)[0]
                rid = re.search(r'(\d{4}-\d{4,6})', ph)
                out.append({'id': rid.group(1) if rid else path.rsplit('/', 1)[-1], 't': jp.get('title'), 'l': ltxt, 'd': iso(jp.get('datePosted')),
                            'dept': '', 'desc': txt, 'url': 'https://careers.arm.com' + path})
            time.sleep(0.3)
    return out


FETCH = {
    'amd': amd,
    'ms': lambda: eightfold('apply.careers.microsoft.com', 'microsoft.com'),
    'mi': lambda: eightfold('careers.micron.com', 'micron.com', 'Taipei', id_is_pid=True),
    'qc': lambda: eightfold('careers.qualcomm.com', 'qualcomm.com'),
    'az': amazon,
    'ts': tesla,
    'dl': dell,
}
# Not fetched here (kept from the Claude version):
#  - NVIDIA, Intel, HP, HPE, Broadcom (Workday): blocked from GitHub's servers (HTTP 429 / challenge page), tested 2026-12-06.
#    workday() is kept so it can be re-enabled: add e.g. 'nv': lambda: workday('nvidia.wd5.myworkdayjobs.com', 'nvidia', 'NVIDIAExternalCareerSite', strip_jr=True)
#  - Arm: search pages don't paginate for a script, so roles would be wrongly marked Closed. arm() kept for later.
#  - Google, Meta, Apple, Lenovo, Cisco: no public API usable by a plain script.
ARR = {'amd': 'AMD', 'nv': 'NV', 'gg': 'GG', 'ms': 'MS', 'ap': 'AP', 'mt': 'MT', 'in': 'IN', 'mi': 'MI', 'hp': 'HP', 'he': 'HE',
       'ln': 'LN', 'cs': 'CS', 'az': 'AZ', 'ts': 'TS', 'ar': 'AR', 'qc': 'QC', 'bc': 'BC'}


def to_row(k, r):
    if k == 'amd':
        return [r['id'], r['t'], 'Taipei', r.get('dept', ''), r['d'], summary(r['desc']), r.get('sal', '')]
    if k == 'nv':
        return [r['id'], r['t'], r['l'], r['d']]
    if k == 'ms':
        return [r.get('pid') or r['id'], r['id'], r['t'], r['l'], r.get('dept', ''), r['d']]
    return [r['id'], r['t'], r['l'], r['d'], r.get('dept', ''), summary(r['desc']), r.get('url', '')]


def row_id(k, row):
    return str(row[1] if k == 'ms' else row[0])


def main():
    A = json.load(open('data/arrays.json', encoding='utf8'))
    D = json.load(open('site/desc.json', encoding='utf8'))
    H = json.load(open('site/history.json', encoding='utf8'))
    DL = json.load(open('site/dell.json', encoding='utf8'))
    for key in ('closed', 'snap', 'upd', 'rep', 'chg', 'fs'):
        H.setdefault(key, {})
    report = {'date': TODAY, 'ok': {}, 'failed': {}, 'new': {}, 'closed': {}, 'debug': DEBUG}
    only = set(sys.argv[1:])
    for k, f in FETCH.items():
        if only and k not in only:
            continue
        try:
            got = f()
            if not got:
                raise RuntimeError('0 jobs returned (site changed or blocked)')
        except Exception as e:
            report['failed'][k] = f'{type(e).__name__}: {e}'[:300]
            traceback.print_exc()
            continue
        got = {r['id']: r for r in got if r.get('id')}
        if k == 'dl':
            prev = {j['id']: j for j in DL.get('jobs', [])}
            new_ids = [i for i in got if i not in prev or (prev[i].get('cl') and prev[i].get('ext'))]
            jobs = []
            for i, r in got.items():
                if i in prev and prev[i].get('cl') and prev[i].get('ext'):
                    H['rep'][f'dl:{i}'] = TODAY
                jobs.append({'id': i, 't': r['t'], 'l': r['l'], 'd': r['d'], 'f': r['dept'], 's': r['desc'], 'sg': r.get('sg', ''), 'ext': 1})
            # roles seeded from Dell's internal system that never appeared on the public site are dropped, not marked Closed
            report.setdefault('dell_dropped_not_public', len([1 for i, j in prev.items() if i not in got and not j.get('ext')]))
            gone = [j for i, j in prev.items() if i not in got and j.get('ext')]
            for j in gone:
                j.setdefault('cl', TODAY)
                if (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(j['cl'])).days <= 60:
                    jobs.append(j)
            DL = {'asof': TODAY, 'jobs': jobs}
            report['new'][k] = len(new_ids); report['closed'][k] = len([j for j in gone if j['cl'] == TODAY])
        else:
            name = ARR[k]; prev_rows = A[name]
            prev = {row_id(k, row): row for row in prev_rows}
            rows, new_ids = [], []
            for i, r in got.items():
                row = to_row(k, r)
                if i in prev:
                    old = prev[i]
                    if old[1 if k != 'ms' else 2] != row[1 if k != 'ms' else 2]:
                        H['chg'][f'{k}:{i}'] = TODAY
                    # keep the fullest official description (older entries were sometimes shortened)
                    if r.get('desc') and len(r['desc']) > len(D.get(f'{k}:{i}', '')) * 1.1:
                        D[f'{k}:{i}'] = r['desc']; report.setdefault('desc_filled', {}).setdefault(k, 0); report['desc_filled'][k] += 1
                else:
                    new_ids.append(i)
                    D[f'{k}:{i}'] = r['desc']
                if k == 'in' and r.get('url'):
                    A['INU'][r['id']] = r['url']
                rows.append(row)
            # closed: keep as history objects for 60 days
            cl = [c for c in H['closed'].get(k, []) if str(c.get('id')) not in got]
            for c in H['closed'].get(k, []):
                if str(c.get('id')) in got:
                    H['rep'][f'{k}:{c["id"]}'] = TODAY
            for i, old in prev.items():
                if i not in got:
                    t = old[2] if k == 'ms' else old[1]
                    l = old[3] if k == 'ms' else old[2]
                    d = old[5] if k == 'ms' else (old[4] if k == 'amd' else old[3] if len(old) > 3 else '')
                    cl.append({'id': i, 't': t, 'l': l, 'd': d, 'f': fn(t), 'lv': lv(t), 's': D.get(f'{k}:{i}', ''), 'u': old[6] if len(old) > 6 and k != 'amd' else '', 'cl': TODAY})
            H['closed'][k] = [c for c in cl if (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(c['cl'])).days <= 60]
            A[name] = rows
            report['new'][k] = len(new_ids); report['closed'][k] = sum(1 for i in prev if i not in got)
        H['upd'][k] = TODAY
        report['ok'][k] = len(got)
    if not report['ok']:
        json.dump(report, open('data/last_run.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
        print('nothing fetched; data unchanged'); return
    # weekly snapshot of open counts
    snap = {k: len(A[v]) for k, v in ARR.items()}
    snap['dl'] = sum(1 for j in DL.get('jobs', []) if not j.get('cl'))
    H['snap'][TODAY] = snap
    cut = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=60)).isoformat()
    for key in ('rep', 'chg'):
        H[key] = {i: d for i, d in H[key].items() if d >= cut}
    A['ASOF'] = TODAY
    json.dump(A, open('data/arrays.json', 'w', encoding='utf8'), ensure_ascii=False, indent=0)
    json.dump(D, open('site/desc.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    json.dump(H, open('site/history.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    json.dump(DL, open('site/dell.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'))
    write_datajs(A)
    json.dump(report, open('data/last_run.json', 'w', encoding='utf8'), ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False, indent=1))


def write_datajs(A):
    raw = {n: A[n] for n in list(ARR.values()) + ['INU', 'ASOF']}
    open('site/data.js', 'w', encoding='utf8').write('var RAW=' + json.dumps(raw, ensure_ascii=False, separators=(',', ':')) + ';\n')


# ---- ports of the page's classification (keep in sync with FNR / lv in index.html) ----
FNR = [
    ('財務/會計', r'\b(financ\w*|controller|accounting|accountant|treasury|tax|fp a|audit\w*|revenue|credit|billing|payable|receivable|business operations|bizops)\b'),
    ('法務/法遵', r'\b(legal|counsel|attorney|compliance|government affairs|public policy|regulatory affairs|regulation|export control|trade compliance|privacy|post merger)\b'),
    ('人資/行政', r'\b(hr|hrbp|human resources?|recruit\w*|talent|people partner|compensation|payroll|benefits|learning and development|real estate|workplace|facilities|administrative|admin|assistant|receptionist)\b'),
    ('行銷/公關', r'\b(marketing|brand|campaign|corporate communications|communications (manager|specialist|lead)|marcom|pr|public relations|events?|demand generation|go to market|gtm|social media)\b'),
    ('產品管理', r'\b(product manager|product management|product owner|product line|product planning|product strategy|offering manager|product lead|portfolio manager)\b'),
    ('專案/Program 管理', r'\b(program manager|project manager|tpm|program management|project management|pmo|release manager|engineering project|project engineering|program lead|product development manager)\b'),
    ('供應鏈/採購', r'\b(commodity|sourcing|procurement)\b'),
    ('應用/客戶工程', r'\b(applications? engineer\w*|fae|field application\w*|solutions? architect|solutions? engineer|customer engineer\w*|support engineer|technical support|technical account|professional services?|consult\w*|customer support|services? engineer|field engineer|pre ?sales)\b'),
    ('業務', r'\b(sales|account manager|account executive|key account|accounts|business development|partner|channel|territory|customer success|store|growth|strategist|distributor|alliances?)\b'),
    ('IC 設計/驗證', r'\b(asics?|soc|rtl|design verification|dv|dft|silicon|layout|vlsi|physical design|analog design|mixed signal|fpga|substrates?|packag\w*|process integration|digital design|timing|synthesis|circuit design|ip design|pmic)\b'),
    ('AI/資料', r'\b(machine learning|deep learning|data scien\w*|data engineer\w*|research scientist|applied scientist|computer vision|llm|cuda|ai engineer|ai software|edge ai)\b'),
    ('測試/驗證', r'\b(validation|verification engineer|test engineer\w*|test development|testing|system test|sit|qualification|performance (engineer|validation|test\w*)|compatibility|characterization|bring up|debug\w*|diagnostics?|qa|qe)\b'),
    ('軟體/韌體', r'\b(firmware|fw|bios|uefi|bmc)\b'),
    ('IT/資安', r'\b(it|information technology|cyber\w*|security|identity|sap|erp)\b'),
    ('品質/可靠度', r'\b(quality|reliability|failure analysis|rma|yield|safety|ehs|certification|emc|warranty)\b'),
    ('製造/營運', r'\b(manufactur\w*|mfg|assembly|process engineer\w*|industrial engineer|equipment|technician|factory|industrialization)\b'),
    ('機構/熱流', r'\b(mechanical|thermal|cooling|structural|fea|enclosure|chassis|industrial design|product design engineer|mech)\b'),
    ('電子/電源', r'\b(electrical|signal integrity|power integrity|pcb|pcba|board design|power engineer|power supply|optics|optical|rf|antenna|battery|acoustic)\b'),
    ('硬體/系統', r'\b(hardware|hw|systems? design|systems? engineer\w*|systems? architect|interconnect|systems? manager)\b'),
    ('軟體/韌體', r'\b(software|developer|sre|linux|kernel|drivers?|bsp|embedded|devops|backend|frontend|full stack|automation|sw|sdk|cloud|infrastructure|programmer)\b'),
    ('AI/資料', r'\b(ai|ml|analytics|inference|data)\b'),
    ('供應鏈/採購', r'\b(supply chain|purchas\w*|buyer|planner|planning|logistics|materials?|inventory|import|export|supplier)\b'),
    ('製造/營運', r'\b(operations?|production|lab|npi|data center)\b'),
    ('電子/電源', r'\b(electronics?|power|board|analog|display|camera|sensor|audio|wireless|circuit)\b'),
    ('硬體/系統', r'\b(platform|storage|server|workstation|notebook|component|engineer\w*|eng)\b'),
]


def fn(t):
    s = ' ' + re.sub(r'\s+', ' ', re.sub(r'[_/,()\-–—|:&;.\[\]]', ' ', (t or '').lower())) + ' '
    for cat, rx in FNR:
        if re.search(rx, s):
            return cat
    return '其他'


def lv(t):
    s = (t or '').lower()
    if 'intern' in s:
        return '實習'
    if re.search(r'new college|new grad', s):
        return '新鮮人'
    if re.search(r'director|principal|head of|senior manager|sr\.? manager', s) or ('manager' in s and not re.search(r'program|project|product|tpm|account|supply|sourcing|planner|quality', s)):
        return '主管/Principal'
    if re.search(r'senior|sr\.? |sr$', s + ' '):
        return 'Senior'
    return '一般'


if __name__ == '__main__':
    if sys.argv[1:2] == ['--datajs-only']:
        write_datajs(json.load(open('data/arrays.json', encoding='utf8')))
    else:
        main()
