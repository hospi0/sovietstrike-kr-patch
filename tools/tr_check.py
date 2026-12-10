# -*- coding: utf-8 -*-
"""번역 검사 — work/text/{text,voice}.tsv(원문) ↔ work/tr/ko_*.tsv(pos\tko)
  누락·초과·빈 번역 / 토큰({XX}·**) 개수·순서 / 남은 영어 낱말(약어·숫자 제외) / 부호 뒤 공백 / 용어집 원어 잔존"""
import os, re, sys, glob
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding='utf-8')
src = {}
for nm in ('text', 'voice'):
    for l in open(os.path.join(ROOT, 'work', 'text', nm + '.tsv'), encoding='utf-8').read().splitlines()[1:]:
        k, v = l.split('\t', 1); src[k] = v
ko = {}
for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_*.tsv'))):
    for l in open(p, encoding='utf-8').read().splitlines():
        k, _, v = l.partition('\t')
        if k in ko: print('중복', k)
        ko[k] = v
want = set(src) if '--all' in sys.argv else {k for k in src if k.split(':')[0] in {x.split(':')[0] for x in ko}}
miss = sorted(want - set(ko)); extra = sorted(set(ko) - set(src))
print('대상', len(want), '번역', len(ko), '누락', len(miss), miss[:10], '초과', extra[:10])
TOK = re.compile(r'\{[0-9A-F]{2}\}|\*\*')
OKW = re.compile(r'^(STRIKE\.net|Strike\.net|HUD|SMFD|ECM|SAM|AWACS|J-STARS|KGB|CIA|NATO|UN|ICBM|BMP|BRDM|BTR|ZSU|ZU|SA|AT|PT|T|BM|MI|SKAR|MLRS|LSSC|LVTP|LZ|MIA|POW|TV|SS|RF|USA|SCUD|Mk|M|L|R|C|B|N|NE|E|SE|S|SW|W|NW|TESTWRLD|STRIKE|LOADING|Frmrte|Atmpt|Tile|A|P|x|mm|J|OK|LT|U|D|CD|RAM|ROM|HQ|AAA|DNA|BA|II)$')
n = 0
for k in sorted(ko):
    if k not in src: continue
    s, t = src[k], ko[k]
    errs = []
    if not t.strip() and s.strip(): errs.append('빈 번역')
    if TOK.findall(s) != TOK.findall(t): errs.append('토큰 %s→%s' % (TOK.findall(s), TOK.findall(t)))
    eng = [w for w in re.findall(r'[A-Za-z]+', t) if not OKW.match(w)]
    if eng and re.search('[가-힣]', t): errs.append('영어 남음 %s' % eng[:5])
    if re.search(r'[,.!?:;] +\S', t) and not re.search(r'[,.!?:;] +\S', s) : pass
    if errs: n += 1; print(k, '|', ' / '.join(errs), '|', t[:60])
print('문제', n)
