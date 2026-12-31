import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import update as u


def pays(n=20):
    return [{'id': f'P{i:02}', 'n': f'Pays {i}', 'pop': [1000000 + i, 2024], 'hs': 'Ancien', 'hg': 'Premier', 'sy': 2020, 'gy': 2020} for i in range(n)]


class Chiffres(unittest.TestCase):
    def go(self, change):
        C, log, alert = pays(), [], []
        new = {o['id']: (o['pop'][0] * 1.01, 2025) for o in C}
        new.update(change(C))
        _, nd, b, ok = u.BANK['pop']
        u.merge(C, 'pop', new, nd, b, ok, log, alert)
        return C, alert

    def test_normal(self):
        C, alert = self.go(lambda C: {})
        self.assertEqual(C[0]['pop'], [1010000, 2025]); self.assertEqual(alert, [])

    def test_aberrant_garde_ancien(self):
        C, alert = self.go(lambda C: {'P03': (5, 2025), 'P04': (9e6, 2025)})
        self.assertEqual(C[3]['pop'], [1000003, 2024]); self.assertEqual(C[4]['pop'], [1000004, 2024]); self.assertEqual(len(alert), 2)
        self.assertEqual(C[5]['pop'][1], 2025)

    def test_plus_ancien_ignore(self):
        C, _ = self.go(lambda C: {'P03': (1000500, 2019)})
        self.assertEqual(C[3]['pop'], [1000003, 2024])

    def test_serie_cassee(self):
        C, alert = self.go(lambda C: {o['id']: (1e9, 2025) for o in C})
        self.assertEqual(C[7]['pop'], [1000007, 2024]); self.assertEqual(len(alert), 1)

    def test_source_vide(self):
        C, log, alert = pays(), [], []
        _, nd, b, ok = u.BANK['pop']
        u.merge(C, 'pop', {}, nd, b, ok, log, alert)
        self.assertEqual(C[0]['pop'], [1000000, 2024]); self.assertEqual(len(alert), 1)


class Dirigeants(unittest.TestCase):
    def src(self, **k):
        d = {f'P{i:02}.hs': {f'Q{i}': ('Ancien', '2020')} for i in range(20)}
        d.update({a.replace('_', '.'): b for a, b in k.items()})
        return d

    def test_deux_passages(self):
        C, st, new = pays(), {}, self.src(P03_hs={'Q99': ('Nouvelle Personne', '2026')})
        u.leaders(C, self.src(), st, [], [])
        u.leaders(C, new, st, [], []); self.assertEqual(C[3]['hs'], 'Ancien')
        u.leaders(C, new, st, [], []); self.assertEqual((C[3]['hs'], C[3]['sy']), ('Nouvelle Personne', 2026))

    def test_retour_en_arriere(self):
        C, st, new = pays(), {}, self.src(P03_hs={'Q99': ('Vandale', '2026')})
        for s in (self.src(), new, self.src(), new):
            u.leaders(C, s, st, [], [])
        self.assertEqual(C[3]['hs'], 'Ancien')

    def test_trop_de_changements(self):
        C, st = pays(), {}
        new = {k: {'Q9': ('X', '2026')} for k in self.src()}
        for s in (self.src(), new, new):
            u.leaders(C, s, st, [], [])
        self.assertTrue(all(o['hs'] == 'Ancien' for o in C))

    def test_plus_ancien_refuse(self):
        for an in ('2015', ''):
            C, st, al = pays(), {}, []
            for s in (self.src(), *[self.src(P03_hs={'Q9': ('Prédécesseur', an)})] * 2):
                u.leaders(C, s, st, [], al)
            self.assertEqual(C[3]['hs'], 'Ancien'); self.assertEqual(len(al), 1)

    def test_meme_personne(self):
        C, st, al = pays(), {}, []
        C[3]['hs'] = 'Vahagn Khatchatourian'
        for s in (self.src(), *[self.src(P03_hs={'Q9': ('Vahagn Khatchatrian', '2020')})] * 2):
            u.leaders(C, s, st, [], al)
        self.assertEqual(C[3]['hs'], 'Vahagn Khatchatourian'); self.assertEqual(al, [])

    def test_plusieurs(self):
        C, st, al = pays(), {}, []
        new = self.src(P03_hs={'Q8': ('A', '2026'), 'Q9': ('B', '2026')})
        for s in (self.src(), new, new):
            u.leaders(C, s, st, [], al)
        self.assertEqual(C[3]['hs'], 'Ancien'); self.assertEqual(len(al), 1)


class Wikidata(unittest.TestCase):
    def test_en_poste(self):
        def c(q, rank='normal', **quals):
            return {'rank': rank, 'mainsnak': {'snaktype': 'value', 'datavalue': {'value': {'id': q}}},
                    'qualifiers': {p: [{'datavalue': {'value': {'time': f'+{y}-01-01T00:00:00Z'}}}] for p, y in quals.items()}}
        self.assertEqual(u.current([c('Q1', P580=2010, P582=2017), c('Q2', P580=2017)]), {'Q2': '2017'})
        self.assertEqual(u.current([c('Q1'), c('Q2', 'preferred', P580=2024), c('Q3', 'deprecated')]), {'Q2': '2024'})


class Noms(unittest.TestCase):
    def test_filtre(self):
        for ok in ('Gitanas Nausėda', "Mia Mottley", 'Tô Lâm', 'Charles III', 'Yoweri K. Museveni'):
            self.assertTrue(u.clean(ok), ok)
        for ko in ('<img src=x>', 'Q123', '@quelquun', '', 'x' * 80):
            self.assertFalse(u.clean(ko), ko)


class Fichier(unittest.TestCase):
    def test_donnees(self):
        rows = u.load()
        self.assertEqual(len(rows), 196)


if __name__ == '__main__':
    unittest.main()
