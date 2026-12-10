# -*- coding: utf-8 -*-
"""번역 TSV 만들기 → work/text/{text,voice}.tsv + my files/tsv/sovietstrike_NNN.tsv (18 KB 단위, 머리 = 번호 위치 EN KO)
  화면 글자: STRKTEXT.IDF·SMFD/*TEXT.IDF 의 항목(빈칸·' '·파일 이름 *.xa/*.wve 제외). 위치 = 파일:번호
  음성: work/voice/{xa,vid,af}_asr.tsv 받아쓰기 구간. 위치 = xa:클립@시작-끝 / vid:번호@… / af:이름@…
  ★제어 바이트 0x0B 는 {0B}, 0x85 는 … 로 적고 빌더가 되돌린다."""
import os, re, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sidf
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXTS = ['STRKTEXT.IDF'] + ['SMFD/%sTEXT.IDF' % m for m in ('CRIM', 'DRAC', 'BLKS', 'KHYB', 'KREM')]
SKIP = re.compile(r'^\s*$|^\w+\.(xa|wve|fsv)$', re.I)   # 음성·동영상 파일 이름


def enc_show(b):
    s = ''
    for c in b:
        if c == 0x85: s += '…'
        elif 0x20 <= c < 0x7F: s += chr(c)
        else: s += '{%02X}' % c
    return s


def text_rows():
    rows = []
    for f in TEXTS:
        for i, it in enumerate(sidf.read(open(os.path.join(ROOT, 'work', 'disc0', f), 'rb').read())):
            assert it.endswith(b'\0') and b'\0' not in it[:-1], (f, i)
            t = enc_show(it[:-1])
            if SKIP.match(t): continue
            rows.append(('%s:%d' % (os.path.basename(f).split('.')[0], i), t))
    return rows


def voice_rows():
    rows = []
    for k in ('xa', 'vid'):                                   # af = 맵 조각(효과음 의심) — 청취 확인 뒤
        p = os.path.join(ROOT, 'work', 'voice', k + '_asr.tsv')
        if not os.path.exists(p): print('없음', p); continue
        for ln in open(p, encoding='utf-8').read().splitlines()[1:]:
            c, a, b, en = ln.split('\t')
            rows.append(('%s:%s@%s-%s' % (k, c, a, b), en))
    return rows


def write_split(stem, rows, lim=18 * 1024):
    od = os.path.join(ROOT, 'my files', 'tsv'); os.makedirs(od, exist_ok=True)
    for p in glob.glob(os.path.join(od, stem + '_*.tsv')): os.remove(p)
    head = '번호\t위치\tEN\tKO\n'; buf = head; k = 0; n = 0
    for num, (pos, en) in enumerate(rows, 1):
        ln = '%05d\t%s\t%s\t\n' % (num, pos, en)
        if len((buf + ln).encode('utf-8')) > lim:
            k += 1; open(os.path.join(od, '%s_%03d.tsv' % (stem, k)), 'w', encoding='utf-8', newline='\n').write(buf); buf = head
        buf += ln
    k += 1; open(os.path.join(od, '%s_%03d.tsv' % (stem, k)), 'w', encoding='utf-8', newline='\n').write(buf)
    return k


if __name__ == '__main__':
    T = text_rows(); V = voice_rows()
    os.makedirs(os.path.join(ROOT, 'work', 'text'), exist_ok=True)
    for nm, R in (('text', T), ('voice', V)):
        open(os.path.join(ROOT, 'work', 'text', nm + '.tsv'), 'w', encoding='utf-8', newline='\n').write(
            'pos\ten\n' + ''.join('%s\t%s\n' % r for r in R))
    print('화면 글자', len(T), '음성 구간', len(V))
    if '--tsv' in sys.argv: print('TSV', write_split('sovietstrike', T + V), '개')
