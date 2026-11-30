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
