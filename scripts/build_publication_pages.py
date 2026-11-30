#!/usr/bin/env python3
"""Generate individual bibliography pages for contributions without a paper URL."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_pages(root=ROOT):
    data = json.loads((root / 'data/researchmap.json').read_text())
    english = json.loads((root / 'data/english.json').read_text())
    output = root / 'content/paper-records'
    output.mkdir(parents=True, exist_ok=True)
    def translate(text):
        for source, target in english['replacements'].items():
            text = text.replace(source, target)
        return text
    count = 0
    for section in data['sections']:
        if section['id'] not in {'published_papers', 'misc'}:
            continue
        for item in section['items']:
            if item.get('paper_url'):
                continue
            if not item['id'].isdigit():
                raise ValueError('Unexpected publication ID')
            translation = english['records'].get(item['id'], {})
            translated = translation.get('source_title') == item['title']
            page = {
                'title': translation['title'] if translated else item['title'],
                'type': 'publication-record', 'share': False,
                'authors_text': translate(item['authors']),
                'citation_details': [translate(d) for d in item['details']],
                'citation_labels': [translate(d) for d in item['labels']],
                'source_record': item['url'] + '?lang=en',
                'original_title': item['title'] if translated else '',
                'summary': 'Bibliographic information for this scholarly contribution.',
            }
            (output / (item['id'] + '.md')).write_text(
                json.dumps(page, ensure_ascii=False, indent=2) + '\n')
            count += 1
    print(f'Generated {count} individual publication records')


if __name__ == '__main__':
    build_pages()
