# -*- coding: utf-8 -*-
"""한글 코덱·글리프 (2026-12-09)
  한글 1자 = 2바이트: 앞 = LEAD0(0xB5) + k // NT, 뒤 = trail_byte(k % NT) (0x21~0xFE, 0x88 커서 제외: NT = 221 → 공백·끝·줄바꿈·커서와 안 겹침)
  글리프 번호 k = 음절 목록(work/tr 번역에 쓰인 음절 + '·') 순서. 글리프 = Galmuri11 BDF 12×12, 행 = u16(비트15 = 맨 왼쪽).
  ★인코딩 누락(목록 밖 글자)은 예외 — 조용히 넘기지 않는다."""
import os, glob, sys, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bdf

LEAD0 = 0xB5                                    # 2026-12-09: 0x88 = 게임 타자기 커서 글자(AC8C) → 겹침. 0xB5~0xB9 = 실행 파일에서 글자로 안 쓰임(계산표 숫자뿐)
NT = 0xDD                                       # 뒤 바이트 = 0x21~0xFE 중 0x88(게임 커서 글자) 뺀 221개
CURSOR = 0x88


def trail_byte(t):
    b = 0x21 + t
    return b + 1 if b >= CURSOR else b


def trail_index(b):
    assert 0x21 <= b <= 0xFE and b != CURSOR
    return b - 0x21 - (1 if b > CURSOR else 0)
EXTRA = '·'
BDF = r'C:\claude\utils\font\Galmuri-v2.40.3\Galmuri11.bdf'


def syllables():
    s = set()
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            s |= {c for c in l.partition('\t')[2] if '가' <= c <= '힣'}
    return sorted(s) + [EXTRA]


class Codec:
    def __init__(self, chars=None):
        self.chars = chars or syllables()
        self.k = {c: i for i, c in enumerate(self.chars)}
        nlead = (len(self.chars) + NT - 1) // NT
        assert LEAD0 + nlead <= 0x100
        self.nlead = nlead

    def encode(self, s):
        out = bytearray(); i = 0
        while i < len(s):
            m = re.match(r'\{([0-9A-F]{2})\}', s[i:])
            if m: out.append(int(m.group(1), 16)); i += 4; continue
            c = s[i]; i += 1
            if c == '…': out.append(0x85); continue
            if c in self.k:
                k = self.k[c]; out += bytes((LEAD0 + k // NT, trail_byte(k % NT))); continue
            o = ord(c)
            if 0x20 <= o < 0x7F: out.append(o); continue
            raise ValueError('인코딩 불가 글자 %r in %r' % (c, s))
        return bytes(out)

    def glyph_rows(self):
        g, meta = bdf.load(BDF)
        rows_all = []
        for c in self.chars:
            gg = g[ord(c)]
            w, h, xo, yo, rows = gg
            px = bdf.render(gg, meta['ascent'], cell=16)
            # 잉크 위쪽 행을 0행으로(한글 = 11행), 왼쪽 0열
            ink = [y for y in range(16) if any(px[y])]
            top = ink[0] if ink else 0
            if c == EXTRA:                                  # 가운뎃점은 세로 가운데 그대로(한글 행 기준)
                top = meta['ascent'] - 11
            rr = []
            for y in range(12):
                yy = top + y; v = 0
                if 0 <= yy < 16:
                    for x in range(12):
                        if px[yy][x]: v |= 0x8000 >> x
                rr.append(v)
            rows_all.append(rr)
        return rows_all
