"""Met à jour docs/data.json sans IA. Bibliothèque standard uniquement.

Principe : un chiffre n'est remplacé que s'il est au moins aussi récent et reste plausible.
Sinon l'ancien est gardé et le cas est écrit dans report.md, que le workflow transforme en alerte.
"""
import csv, gzip, io, json, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parent
DATA, STATE, REPORT = ROOT / 'docs/data.json', ROOT / 'leaders.json', ROOT / 'report.md'
UA = {'User-Agent': 'country-data-updater/1.0 (Python-urllib)', 'Accept': 'application/json, text/csv, */*', 'Accept-Encoding': 'gzip'}

ratio = lambda lo, hi: lambda old, new: lo <= new / old <= hi if old else True
diff = lambda d: lambda old, new: abs(new - old) <= d
# clé : (indicateur Banque mondiale, décimales, bornes absolues, variation admise)
BANK = {
    'pop': ('SP.POP.TOTL', 0, (500, 3e9), ratio(.85, 1.15)),
    'gdp': ('NY.GDP.MKTP.CD', 0, (1e6, 1e14), ratio(.5, 2)),
    'pc': ('NY.GDP.PCAP.CD', 0, (50, 5e5), ratio(.5, 2)),
    'esp': ('SP.DYN.LE00.IN', 1, (30, 95), diff(6)),
    'inf': ('FP.CPI.TOTL.ZG', 1, (-20, 2000), lambda old, new: abs(new - old) <= max(15, abs(old))),
    'dmi': ('MS.MIL.XPND.CD', 0, (1e4, 3e12), ratio(.4, 2.5)),
    'dmp': ('MS.MIL.XPND.GD.ZS', 2, (0.001, 60), lambda old, new: abs(new - old) <= max(1.5, old * .6)),
    'eff': ('MS.MIL.TOTL.P1', 0, (10, 5e6), ratio(.4, 2.5)),
}
# clé : (fichier, colonne, multiplicateur, décimales, bornes, variation admise)
OWID = 'https://raw.githubusercontent.com/owid/%s'
ENERGY, CO2 = OWID % 'energy-data/master/owid-energy-data.csv', OWID % 'co2-data/master/owid-co2-data.csv'
CSV = {
    'ele': (ENERGY, 'electricity_generation', 1e9, 0, (0, 3e13), ratio(.5, 2)),
    'elh': (ENERGY, 'per_capita_electricity', 1, 0, (0, 1e5), ratio(.5, 2)),
    'elb': (ENERGY, 'low_carbon_share_elec', 1, 1, (0, 100), diff(35)),
    'car': (CO2, 'co2', 1e6, 0, (0, 3e10), ratio(.5, 2)),
    'cah': (CO2, 'co2_per_capita', 1, 2, (0, 80), lambda old, new: abs(new - old) <= max(.5, old * .6)),
}
WIKI = 'https://www.wikidata.org/w/api.php?format=json&maxlag=5&'
MAX_LEADERS = 8   # au-delà, on suspecte un problème de source et on ne change rien


def clean(name):
    """Lettres et ponctuation simple seulement : jamais de code HTML ni de mention."""
    return 1 < len(name) <= 60 and all(ch.isalpha() or unicodedata.combining(ch) or ch in " .,'’ʻʼ()-" for ch in name)


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                body = r.read()
                return gzip.decompress(body) if r.headers.get('Content-Encoding') == 'gzip' else body
        except Exception as e:
            http = isinstance(e, urllib.error.HTTPError)
            wait = e.headers.get('Retry-After', '') if http else ''
            text = re.sub(r'<style.*?</style>|<[^>]+>|\s+', ' ', e.read().decode('utf-8', 'replace'), flags=re.S) if http else ''
            print(f'Essai {i + 1} raté ({why(e)}, attendre {wait or "-"}) : {url[:45]}', ' '.join(text.split())[:700], flush=True)
            if i == tries - 1:
                raise
            wait = max(int(wait) if wait.isdigit() else 0, 10 * (i + 1))
            if wait > 120:   # le site demande une longue pause : on réessaiera la semaine suivante
                raise
            time.sleep(wait)   # respecte le délai demandé par le site


def why(e):
    return f'erreur {e.code}' if isinstance(e, urllib.error.HTTPError) else type(e).__name__


def bank(code):
    y = date.today().year
    d = json.loads(get(f'https://api.worldbank.org/v2/country/all/indicator/{code}?format=json&per_page=20000&date={y - 7}:{y}'))
    if d[0]['pages'] != 1:
        raise ValueError('réponse incomplète')
    out = {}
    for r in d[1]:
        c, v, t = r['countryiso3code'], r['value'], int(r['date'])
        if c and v is not None and (c not in out or t > out[c][1]):
            out[c] = (v, t)
    return out


def owid(text, col, mul):
    out, lo = {}, date.today().year - 5
    for r in csv.DictReader(io.StringIO(text)):
        c, t = r['iso_code'], int(r['year'])
        if len(c) == 3 and t >= lo and r[col] and (c not in out or t > out[c][1]):
            out[c] = (float(r[col]) * mul, t)
    return out


def merge(rows, key, new, nd, bounds, plausible, log, alert):
    """Applique une série. Renvoie le nombre de valeurs changées."""
    have = [o for o in rows if key in o and o[key]]
    if len([o for o in have if o['id'] in new]) < .8 * len(have):
        alert.append(f'{key} : la source ne couvre plus assez de pays, série gardée telle quelle.')
        return 0
    todo, odd = [], []
    for o in rows:
        if o['id'] not in new:
            continue
        v, t = new[o['id']]
        v = round(v, nd) if nd else round(v)
        old = o.get(key)
        if key in ('dmi', 'dmp', 'eff') and v == 0:
            continue
        if old and (t < old[1] or [v, t] == old):
            continue
        if not bounds[0] <= v <= bounds[1] or (old and not plausible(old[0], v)):
            odd.append(f"{key}, {o['n']} : {old[0] if old else 'rien'} ({old[1] if old else '-'}) deviendrait {v} ({t}), ancien gardé.")
            continue
        todo.append((o, [v, t]))
    if len(odd) > max(5, .1 * len(have)):
        alert.append(f'{key} : {len(odd)} valeurs aberrantes, série entière gardée telle quelle.')
        return 0
    alert += odd
    for o, w in todo:
        o[key] = w
    if todo:
        log.append(f'{key} : {len(todo)} pays mis à jour.')
    return len(todo)


LIMIT = 600   # secondes accordées à Wikidata, pour ne jamais bloquer le reste
stats = {'n': 0, 'prochaine': 0, 'fin': float('inf')}


def wiki(**args):
    for i in range(4):
        if time.time() > stats['fin']:
            raise TimeoutError
        time.sleep(max(0, stats['prochaine'] - time.time()))
        stats['prochaine'] = time.time() + 7   # Wikidata accepte environ 10 demandes par minute
        stats['n'] += 1
        if stats['n'] % 10 == 1:
            print(time.strftime('%H:%M:%S'), 'Wikidata, demande', stats['n'], flush=True)
        d = json.loads(get(WIKI + urllib.parse.urlencode(args)))
        if 'error' not in d:
            return d
        if d['error'].get('code') != 'maxlag':
            break
        time.sleep(30)
    raise ValueError(d['error'].get('code'))


def current(claims):
    """Personnes en poste : meilleur rang, sans date de fin."""
    best = [c for c in claims if c['rank'] == 'preferred'] or [c for c in claims if c['rank'] == 'normal']
    out = {}
    for c in best:
        q = c.get('qualifiers', {})
        if 'P582' in q or c['mainsnak'].get('snaktype') != 'value':
            continue
        start = q.get('P580', [{}])[0].get('datavalue', {}).get('value', {}).get('time', '')
        out[c['mainsnak']['datavalue']['value']['id']] = start[1:5]
    return out


def chunks(items, n=50):
    items = list(items)
    return [items[i:i + n] for i in range(0, len(items), n)]


def country_ids(state):
    """Identifiant Wikidata de chaque pays, trouvé une fois puis gardé dans leaders.json."""
    known = state.setdefault('pays', {})
    todo = {t: i for i, t in json.loads((ROOT / 'countries.json').read_text('utf-8')).items() if i not in known}
    for part in chunks(todo):
        d = wiki(action='wbgetentities', sites='enwiki', titles='|'.join(part), props='sitelinks', sitefilter='enwiki')
        for q, e in d['entities'].items():
            iso = todo.get(e.get('sitelinks', {}).get('enwiki', {}).get('title'))
            if iso:
                known[iso] = q
    lost = [t for t, i in todo.items() if i not in known]
    if lost:
        print('Pays introuvables sur Wikidata :', ', '.join(lost))
    return known


def wikidata(state):
    stats['fin'] = time.time() + LIMIT
    found, names, known = {}, {}, country_ids(state)
    iso_of = {q: i for i, q in known.items()}
    for part in chunks(iso_of, 10):
        for q, e in wiki(action='wbgetentities', ids='|'.join(part), props='claims')['entities'].items():
            iso, claims = iso_of.get(q), e.get('claims', {})
            if not any(c['mainsnak'].get('datavalue', {}).get('value') == iso for c in claims.get('P298', [])):
                print('Code ISO différent, pays ignoré :', iso, q)
                known.pop(iso, None)
                continue
            for kind, prop in (('hs', 'P35'), ('hg', 'P6')):
                people = current(claims.get(prop, []))
                if people:
                    found[f'{iso}.{kind}'] = people
    for part in chunks(sorted({q for people in found.values() for q in people})):
        for q, e in wiki(action='wbgetentities', ids='|'.join(part), props='labels', languages='fr|mul|en')['entities'].items():
            lab = e.get('labels', {})
            name = next((lab[x]['value'].strip() for x in ('fr', 'mul', 'en') if x in lab), '')
            names[q] = name if clean(name) else ''
    return {k: {q: (names.get(q, ''), start) for q, start in people.items()} for k, people in found.items()}


YEAR = {'hs': 'sy', 'hg': 'gy'}


def words(name):
    plain = ''.join(ch for ch in unicodedata.normalize('NFD', name.lower()) if not unicodedata.combining(ch))
    return {w for w in re.split(r'[^a-z]+', plain) if len(w) > 3}


def leaders(rows, now, state, log, alert):
    """Un dirigeant ne change que si Wikidata donne le même nouveau nom deux passages de suite."""
    ids = {o['id']: o for o in rows}
    seen, wait = state.setdefault('vu', {}), state.setdefault('attente', {})
    if len([k for k in seen if k in now]) < .9 * len(seen):
        alert.append('Dirigeants : réponse de Wikidata incomplète, rien n\'est changé.')
        return None
    ready = []
    for k, people in now.items():
        c, kind = k.split('.')
        if c not in ids:
            continue
        qs = sorted(people)
        if k not in seen:
            seen[k] = qs
            mine, my = ids[c].get(kind), ids[c].get(YEAR[kind])
            newer = [f'{n} ({y})' for n, y in people.values() if y.isdigit() and int(y) > (my or 9999)]
            if mine and newer:
                log.append(f"{ids[c]['n']} : la fiche dit {mine} ({my}), Wikidata dit {', '.join(newer)}.")
        elif qs == seen[k]:
            wait.pop(k, None)
        elif wait.get(k) != qs:
            wait[k] = qs
            log.append(f"{ids[c]['n']} : changement repéré ({', '.join(p[0] for p in people.values())}), à confirmer au prochain passage.")
        else:
            ready.append((k, qs))
    if len(ready) > MAX_LEADERS:
        alert.append(f'Dirigeants : {len(ready)} changements d\'un coup, c\'est suspect, rien n\'est changé.')
        return None
    n = 0
    for k, qs in ready:
        c, kind = k.split('.')
        o, people = ids[c], now[k]
        name, year = people[qs[0]]
        del wait[k]
        seen[k] = qs
        old, my = o.get(kind), o.get(YEAR[kind])
        job = 'chef de l’État' if kind == 'hs' else 'chef du gouvernement'
        if kind == 'hg' and not old:
            if people.keys() != now.get(c + '.hs', {}).keys():   # sinon, c'est le président qui dirige le gouvernement
                alert.append(f"{o['n']} : Wikidata indique {name or 'un nouveau nom'} chef du gouvernement, alors que la fiche n'en affiche pas. À vérifier.")
        elif len(qs) > 1 or not name:
            alert.append(f"{o['n']} : plusieurs dirigeants ou nom manquant ({', '.join(p[0] for p in people.values())}). À vérifier à la main.")
        elif old == name or (year.isdigit() and int(year) == my and words(old) & words(name)):
            pass   # même personne, orthographe différente
        elif not year.isdigit() or (my and int(year) < my):
            alert.append(f"{o['n']} : Wikidata indique {name} ({job}, depuis {year or '?'}), la fiche dit {old} (depuis {my or '?'}). Plus ancien ou sans date : rien n'est changé.")
        else:
            alert.append(f"{o['n']} : {old} remplacé par {name} ({job}). À relire.")
            o[kind], o[YEAR[kind]] = name, int(year)
            n += 1
    return n


def load():
    return json.loads(DATA.read_text('utf-8'))


def save(rows):
    text = '[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in rows) + '\n]'
    tmp = DATA.with_suffix('.tmp')
    tmp.write_text(text, 'utf-8')
    tmp.replace(DATA)


def main():
    rows, log, alert = load(), [], []
    C = [r for r in rows if r['id'] != '_']
    state = json.loads(STATE.read_text('utf-8')) if STATE.exists() else {}
    only = 'dirigeants' in sys.argv[1:]
    for key, (code, nd, b, ok) in ({} if only else BANK).items():
        try:
            merge(C, key, bank(code), nd, b, ok, log, alert)
        except Exception as e:
            alert.append(f'{key} : téléchargement impossible ({why(e)}), série gardée.')
    files = {}
    for key, (url, col, mul, nd, b, ok) in ({} if only else CSV).items():
        try:
            if url not in files:
                files[url] = get(url).decode('utf-8')
            merge(C, key, owid(files[url], col, mul), nd, b, ok, log, alert)
        except Exception as e:
            alert.append(f'{key} : téléchargement impossible ({why(e)}), série gardée.')
    try:
        if leaders(C, wikidata(state), state, log, alert) is not None:   # date affichée seulement si le contrôle a eu lieu
            next(r for r in rows if r['id'] == '_')['d'] = date.today().isoformat()
    except Exception as e:
        alert.append(f'Dirigeants : téléchargement impossible ({why(e)}), rien n\'est changé.')
    if len(C) != 195 or any(not o.get('n') or not o.get('hs') for o in C):
        sys.exit('Fichier de données abîmé, rien n\'est enregistré.')
    save(rows)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), 'utf-8')
    REPORT.write_text(('\n'.join('- ' + a for a in alert) + '\n') if alert else '', 'utf-8')
    print('\n'.join(['Changements :', *(log or ['aucun']), '', 'À vérifier :', *(alert or ['rien'])]))


if __name__ == '__main__':
    main()
