import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/import_researchmap.py'
spec = importlib.util.spec_from_file_location('researchmap', SCRIPT)
rm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rm)


def record(key='published_papers', id='1', title='A paper'):
    return f'''<li class="list-group-item rm-cv-disclosed"><div class="rm-cv-list-content">
    <div><a class="rm-cv-list-title" href="/kazuhiro-it/{key}/{id}">{title}</a></div>
    <div class="rm-cv-list-author">Kazuhiro Ito, Another Author</div>
    <div>A Journal&nbsp;2026年11月<span class="rm-cv-list-label">査読有り</span></div>
    </div></li>'''


def section(key, count, items, next_link=''):
    return f'''<header id="{key}"><span class="rm-cv-header-badge">{count}</span></header>
    <div class="{key}-body"><ul>{items}</ul>{next_link}</div>'''


def portal(papers=None, count=1):
    html = '<html><h1>伊藤 和浩</h1>'
    for key in rm.SECTIONS:
        html += section(key, count if key == 'published_papers' else 0,
                        record() if papers is None and key == 'published_papers' else
                        (papers or '') if key == 'published_papers' else '')
    return html + '</html>'


class ResearchmapTests(unittest.TestCase):
    def api_payload(self, items=None, count=None):
        items = items or []
        return {'rm:user_id': 'R000067095', 'permalink': 'kazuhiro-it', '@graph': [
            {'@type': key, 'total_items': (len(items) if count is None else count)
             if key == 'published_papers' else 0,
             'items': items if key == 'published_papers' else []}
            for key in rm.SECTIONS]}

    def api_paper(self, id='1'):
        return {'rm:id': id, '@id': f'{rm.API}/published_papers/{id}',
                'display': 'disclosed', 'paper_title': {'en': 'A paper'},
                'authors': {'en': [{'name': 'Kazuhiro Ito'}]},
                'publication_name': {'en': 'A Journal'}, 'publication_date': '2026-11',
                'referee': True, 'published_paper_owner_roles': ['lead']}

    def test_public_api_matches_display_format_and_date_precision(self):
        data = rm.read_api(self.api_payload([self.api_paper()]), '2026-11-30')
        paper = data['sections'][0]['items'][0]
        self.assertEqual(paper['title'], 'A paper')
        self.assertEqual(paper['authors'], 'Kazuhiro Ito')
        self.assertEqual(paper['details'], ['A Journal Nov 2026'])
        self.assertEqual(paper['labels'], ['Peer reviewed', 'First author'])
        self.assertEqual(rm.date_text('2026'), '2026')
        self.assertEqual(rm.date_text('9999'), 'Present')
        self.assertEqual(rm.date_text('2026-11-16'), 'Nov 16, 2026')
        self.assertEqual(rm.local_text({'ja': '日本語', 'en': 'English'}), 'English')
        for invalid in ['2026-00', '2026-13', '2026-02-30']:
            with self.assertRaises(ValueError):
                rm.date_text(invalid)

    def test_api_follows_pagination(self):
        urls = []
        def fetch(url):
            urls.append(url)
            return json.dumps({'@type': 'published_papers', 'total_items': 2,
                               'items': [self.api_paper('2')]})
        data = rm.read_api(self.api_payload([self.api_paper()], count=2), '2026-11-30', fetch)
        self.assertEqual(data['sections'][0]['count'], 2)
        self.assertEqual(urls, [rm.API + '/published_papers?start=2&limit=100'])

    def test_paper_link_prefers_doi_and_ignores_index_records(self):
        paper = self.api_paper()
        paper['identifiers'] = {'doi': ['10.1234/example']}
        paper['see_also'] = [{'label': 'url', '@id': 'https://publisher.example/paper'}]
        self.assertEqual(rm.api_record(paper, 'published_papers')['paper_url'], 'https://doi.org/10.1234/example')
        del paper['identifiers']
        self.assertEqual(rm.api_record(paper, 'published_papers')['paper_url'], 'https://publisher.example/paper')
        paper['see_also'] = [{'label': 'j_global', '@id': 'https://jglobal.jst.go.jp/record'}]
        self.assertNotIn('paper_url', rm.api_record(paper, 'published_papers'))

    def test_api_rejects_private_wrong_user_and_duplicates(self):
        private = self.api_paper(); private['display'] = 'researchers_only'
        wrong = self.api_payload(); wrong['rm:user_id'] = 'another-user'
        cases = [self.api_payload([private]), wrong,
                 self.api_payload([self.api_paper(), self.api_paper()])]
        for payload in cases:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                rm.read_api(payload, '2026-11-30')

    def test_api_rejects_incomplete_or_changed_pages(self):
        for page in [
            {'@type': 'published_papers', 'total_items': 3, 'items': [self.api_paper('2')]},
            {'@type': 'published_papers', 'total_items': 2, 'items': []},
        ]:
            with self.subTest(page=page), self.assertRaises(ValueError):
                rm.read_api(self.api_payload([self.api_paper()], count=2), '2026-11-30',
                            lambda _: json.dumps(page))

    def test_preserves_author_date_and_review_flag(self):
        data = rm.read_portal(portal(), '2026-11-30')
        paper = data['sections'][0]['items'][0]
        self.assertEqual(paper['authors'], 'Kazuhiro Ito, Another Author')
        self.assertEqual(paper['details'], ['A Journal 2026年11月'])
        self.assertEqual(paper['labels'], ['査読有り'])

    def test_rejects_blocked_missing_or_nonpublic_content(self):
        for html in ['Forbidden', portal().replace('published_papers-body', 'broken'),
                     portal().replace('rm-cv-disclosed', 'rm-cv-closed')]:
            with self.subTest(html=html[:50]), self.assertRaises(ValueError):
                rm.read_portal(html, '2026-11-30')

    def test_rejects_duplicate_ids(self):
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            rm.read_portal(portal(record() + record(), count=2), '2026-11-30')

    def test_fetches_full_category_when_summary_is_truncated(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return '<h1>伊藤 和浩</h1>' + section(
                'published_papers', 2, record() + record(id='2'))
        data = rm.read_portal(portal(count=2), '2026-11-30', fetch)
        self.assertEqual(len(data['sections'][0]['items']), 2)
        self.assertEqual(calls, [rm.SOURCE + '/published_papers?limit=100'])

    def test_follows_next_page_and_rejects_missing_next(self):
        first = '<h1>伊藤 和浩</h1>' + section('published_papers', 2, record(),
            '<a rel="next" href="?limit=100&amp;page=2">次へ</a>')
        second = '<h1>伊藤 和浩</h1>' + section('published_papers', 2, record(id='2'))
        urls = []
        def fetch(url):
            urls.append(url)
            return second if 'page=2' in url else first
        self.assertEqual(len(rm.read_category('published_papers', 2, fetch)), 2)
        self.assertEqual(len(urls), 2)
        with self.assertRaisesRegex(ValueError, 'next page'):
            rm.read_category('published_papers', 2, lambda _: first.replace('rel="next"', '').replace('次へ', 'unrecognized'))

    def test_source_change_during_pagination_is_rejected(self):
        html = '<h1>伊藤 和浩</h1>' + section('published_papers', 3, record())
        with self.assertRaisesRegex(ValueError, 'source changed'):
            rm.read_category('published_papers', 2, lambda _: html)

    def test_preserves_career_and_award_dates_without_repeating_authors(self):
        for key, column in [('awards', 'col-xs-2'), ('education', 'col-xs-3')]:
            html = f'''<div class="{key}-body"><li class="list-group-item rm-cv-disclosed">
            <div class="rm-cv-list-content"><div class="row"><div class="{column}">2026年4月 - 現在</div>
            <div><a class="rm-cv-list-title" href="/kazuhiro-it/{key}/10">Title</a></div></div>
            <div class="row"><div class="rm-cv-list-author">Author</div></div></div></li></div>'''
            parser = rm.Parser(); parser.feed(html)
            body = parser.root.find(lambda n: n.has(key + '-body'))[0]
            self.assertEqual(rm.parse_records(body, key)[0]['details'], ['2026年4月 - 現在'])

    def test_no_daily_date_only_commits_and_real_edits_are_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'data.json'
            data = rm.read_portal(portal(), '2026-11-30')
            self.assertTrue(rm.save_if_changed(data, output))
            before = output.read_bytes()
            next_day = copy.deepcopy(data); next_day['retrieved_on'] = '2026-12-01'
            self.assertFalse(rm.save_if_changed(next_day, output))
            self.assertEqual(output.read_bytes(), before)
            next_day['sections'][0]['items'][0]['title'] = 'Edited paper'
            self.assertTrue(rm.save_if_changed(next_day, output))
            self.assertEqual(json.loads(output.read_text())['retrieved_on'], '2026-12-01')

    def test_failed_import_keeps_published_data(self):
        with tempfile.TemporaryDirectory() as folder:
            output, html = Path(folder) / 'data.json', Path(folder) / 'portal.html'
            output.write_text('{"keep": true}')
            html.write_text('Maintenance')
            result = subprocess.run([sys.executable, str(SCRIPT), str(html), '--output', str(output)],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_text(), '{"keep": true}')


if __name__ == '__main__':
    unittest.main()
