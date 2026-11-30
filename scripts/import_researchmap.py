#!/usr/bin/env python3
"""Sync public researchmap records; refuse partial or truncated lists.

Usage: python3 scripts/import_researchmap.py /path/to/portal.html --date YYYY-MM-DD
       python3 scripts/import_researchmap.py --fetch
Only explicitly public records are imported. No account/session data is retained.
"""
import argparse
import datetime
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

SOURCE = 'https://researchmap.jp/kazuhiro-it'
SECTIONS = {
    'published_papers': '論文', 'misc': 'MISC', 'awards': '受賞',
    'presentations': '講演・口頭発表等', 'research_projects': '研究助成',
    'social_contribution': '社会貢献活動', 'research_experience': '経歴',
    'education': '学歴',
}


class Node:
    def __init__(self, tag='', attrs=()):
        self.tag, self.attrs, self.children = tag, dict(attrs), []

    def has(self, cls):
        return cls in self.attrs.get('class', '').split()

    def find(self, predicate):
        return [node for node in self.walk() if predicate(node)]

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()

    def text(self):
        return re.sub(r'\s+', ' ', ''.join(
            child.text() if isinstance(child, Node) else child
            for child in self.children)).strip()


class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img',
                       'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if self.stack[-1].tag == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def document(html):
    parser = Parser()
    parser.feed(html)
    root = parser.root
    if '伊藤 和浩' not in root.text():
        raise ValueError('Unexpected researcher or blocked response')
    return root


def parse_records(body, key):
    records = []
    for li in body.find(lambda n: n.tag == 'li' and n.has('list-group-item')):
        if not li.has('rm-cv-disclosed'):
            continue
        content = li.find(lambda n: n.has('rm-cv-list-content'))[0]
        title_node = content.find(lambda n: n.has('rm-cv-list-title'))[0]
        authors = content.find(lambda n: n.has('rm-cv-list-author'))
        flags = content.find(lambda n: n.has('rm-cv-list-label'))
        # Keep researchmap's original ordering, date precision, and spelling.
        details = []
        for child in content.children:
            if not isinstance(child, Node) or child.has('rm-cv-list-author'):
                continue
            if child.find(lambda n: n.has('rm-cv-list-title')):
                if key in {'awards', 'education', 'research_experience'}:
                    dates = child.find(lambda n: n.has('col-xs-2') or n.has('col-xs-3'))
                    details.extend(n.text() for n in dates if n.text())
                continue
            if child.find(lambda n: n.has('rm-cv-list-author')):
                continue
            text = child.text()
            for flag in flags:
                text = text.replace(flag.text(), '')
            text = re.sub(r'\s+', ' ', text).strip()
            if text:
                details.append(unescape(text))
        link = urljoin(SOURCE, title_node.attrs['href'])
        if not link.startswith(SOURCE + '/' + key + '/'):
            raise ValueError('Unexpected record URL: ' + link)
        records.append({
            'id': link.rsplit('/', 1)[-1], 'title': unescape(title_node.text()),
            'authors': authors[0].text() if authors else '',
            'details': details, 'labels': [n.text() for n in flags], 'url': link,
        })
    return records


def read_portal(html, date, fetch=None):
    root = document(html)
    sections = []
    for key, label in SECTIONS.items():
        bodies = root.find(lambda n: n.has(key + '-body'))
        headers = root.find(lambda n: n.attrs.get('id') == key)
        if len(bodies) != 1 or len(headers) != 1:
            raise ValueError(f'Missing section: {key}')
        badges = headers[0].find(lambda n: n.has('rm-cv-header-badge'))
        if len(badges) != 1:
            raise ValueError(f'Missing count: {key}')
        expected = int(badges[0].text())
        records = parse_records(bodies[0], key)
        if len(records) != expected and fetch is not None:
            # Portal summaries may omit older records. Fetch the full category.
            records = read_category(key, expected, fetch)
        if len(records) != expected:
            raise ValueError(f'{key}: expected {expected}, got {len(records)}; export full list')
        if len({record['id'] for record in records}) != len(records):
            raise ValueError(f'Duplicate records in {key}')
        sections.append({'id': key, 'title': label, 'count': expected, 'items': records})
    return {'source': SOURCE, 'retrieved_on': date, 'sections': sections}


def read_category(key, expected, fetch):
    """Follow the site's next-page link; never guess or silently truncate pages."""
    url = f'{SOURCE}/{key}?limit=100'
    visited, records = set(), []
    while url and url not in visited:
        if not url.startswith(f'{SOURCE}/{key}?'):
            raise ValueError('Unexpected pagination URL')
        visited.add(url)
        root = document(fetch(url))
        bodies = root.find(lambda n: n.has(key + '-body'))
        headers = root.find(lambda n: n.attrs.get('id') == key)
        if len(bodies) != 1 or len(headers) != 1:
            raise ValueError(f'Missing category: {key}')
        badges = headers[0].find(lambda n: n.has('rm-cv-header-badge'))
        if len(badges) != 1 or int(badges[0].text()) != expected:
            raise ValueError(f'{key}: source changed during retrieval; retry later')
        records.extend(parse_records(bodies[0], key))
        if len(records) >= expected:
            break
        next_links = root.find(lambda n: n.tag == 'a' and (
            'next' in n.attrs.get('rel', '').split() or
            n.text() in {'次へ', '次', 'Next', '›', '»', '>'}))
        for parent in root.find(lambda n: n.tag == 'li' and n.has('next') and not n.has('disabled')):
            next_links.extend(parent.find(lambda n: n.tag == 'a'))
        urls = {urljoin(url, n.attrs.get('href', '')) for n in next_links}
        urls = {u for u in urls if u.startswith(f'{SOURCE}/{key}?') and u not in visited}
        if len(urls) != 1:
            raise ValueError(f'{key}: cannot identify next page; keeping previous data')
        url = urls.pop()
    if len(records) != expected or len({r['id'] for r in records}) != expected:
        raise ValueError(f'{key}: incomplete or duplicate category data')
    return records


def fetch_public(url):
    """Read public HTML without credentials, with bounded retries and timeout."""
    if not url.startswith(SOURCE):
        raise ValueError('Unexpected source URL')
    for attempt in range(3):
        try:
            request = Request(url, headers={
                'User-Agent': 'KazuhiroItoWebsiteSync/1.0 (+https://k-ito-2424.github.io/)',
                'Accept': 'text/html',
            })
            with urlopen(request, timeout=30) as response:
                if not response.url.startswith(SOURCE):
                    raise ValueError('Unexpected source redirect')
                if 'text/html' not in response.headers.get('Content-Type', ''):
                    raise ValueError('Expected public HTML')
                return response.read().decode('utf-8')
        except (HTTPError, URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def save_if_changed(data, output):
    """Do not commit daily date-only changes; replace data only after validation."""
    if output.exists():
        previous = json.loads(output.read_text())
        if (previous.get('source'), previous.get('sections')) == (data['source'], data['sections']):
            return False
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(output)
    return True


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('html', type=Path, nargs='?', help='Saved HTML; omit with --fetch')
    args.add_argument('--fetch', action='store_true', help='Fetch the public researchmap portal')
    args.add_argument('--date', type=datetime.date.fromisoformat,
                      default=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date())
    args.add_argument('--output', type=Path,
                      default=Path(__file__).resolve().parents[1] / 'data/researchmap.json')
    options = args.parse_args()
    if bool(options.html) == options.fetch:
        args.error('Specify either a saved HTML file or --fetch')
    html = fetch_public(SOURCE) if options.fetch else options.html.read_text()
    data = read_portal(html, options.date.isoformat(), fetch_public if options.fetch else None)
    changed = save_if_changed(data, options.output)
    print('Updated' if changed else 'No changes')
    print(', '.join(f'{s["title"]}: {s["count"]}' for s in data['sections']))
