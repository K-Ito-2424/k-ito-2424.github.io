#!/usr/bin/env python3
"""Import a saved public researchmap portal; refuse partial or truncated lists.

Usage: python3 scripts/import_researchmap.py /path/to/portal.html --date YYYY-MM-DD
Only explicitly public records are imported. No account/session data is retained.
"""
import argparse
import datetime
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin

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


def read_portal(html, date):
    parser = Parser()
    parser.feed(html)
    root = parser.root
    if '伊藤 和浩' not in root.text():
        raise ValueError('Unexpected researcher or blocked response')
    sections = []
    for key, label in SECTIONS.items():
        bodies = root.find(lambda n: n.has(key + '-body'))
        headers = root.find(lambda n: n.attrs.get('id') == key)
        if len(bodies) != 1 or len(headers) != 1:
            raise ValueError(f'Missing section: {key}')
        badges = headers[0].find(lambda n: n.has('rm-cv-header-badge'))
        expected = int(badges[0].text())
        records = []
        for li in bodies[0].find(lambda n: n.tag == 'li' and n.has('list-group-item')):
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
        if len(records) != expected:
            raise ValueError(f'{key}: expected {expected}, got {len(records)}; export full list')
        sections.append({'id': key, 'title': label, 'count': expected, 'items': records})
    return {'source': SOURCE, 'retrieved_on': date, 'sections': sections}


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('html', type=Path)
    args.add_argument('--date', required=True, type=datetime.date.fromisoformat)
    args.add_argument('--output', type=Path,
                      default=Path(__file__).resolve().parents[1] / 'data/researchmap.json')
    options = args.parse_args()
    data = read_portal(options.html.read_text(), options.date.isoformat())
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    print(', '.join(f'{s["title"]}: {s["count"]}' for s in data['sections']))
