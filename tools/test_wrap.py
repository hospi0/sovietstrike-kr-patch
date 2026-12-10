# -*- coding: utf-8 -*-
"""줄바꿈 함수(0x0600B620) 흉내 검산 — R4 상자(+0xA u16 위치, +0xC 버퍼), R5 글꼴, R6 최대 폭, R7 문자열
  → 한 줄 분량 글리프 번호 버퍼 + R3(다음 줄 시작). 파이썬 기대값(공백에서만 끊음, 한글 2바이트 = 폭 12)과 대조. python tools/test_wrap.py"""
import os, sys, struct, glob
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import test_poc, kocodec, sh2sim


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    codec = kocodec.Codec()
    ko = {}
    for p in glob.glob(os.path.join(test_poc.ROOT, 'work', 'tr', 'ko_*TEXT.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t'); ko[k] = v
    M = test_poc.setup()
    font = M.r32(M.r32(0x06070058))
    tab = M.r32(font + 20)
    def wfull(ch):                          # 줄바꿈 함수 폭 = 레코드 폭 + 간격
        off = M.r16(tab + 4 + 2 * (ch - 0x20)); return M.r16(font + off) + M.r16(font + off + 2)
    bad = 0
    for key in ('CRIMTEXT:3', 'CRIMTEXT:12', 'KHYBTEXT:3', 'STRKTEXT:1'):
        b = codec.encode(ko[key]) + bytes(1)
        sa = 0x06003000
        for i, x in enumerate(b): M.w8(sa + i, x)
        box = 0x06003800; buf = 0x06003900
        M.w16(box + 0xA, 0); M.w32(box + 0xC, buf)
        p = sa; lines = []
        while M.r8(p):
            c, _ = test_poc.call(M, 0x0600B620, {4: box, 5: font, 6: 260, 7: p})
            q = c.r[3]
            lines.append(b[p - sa:q - sa])
            if q <= p: print('★전진 없음'); bad += 1; break
            p = q
            while M.r8(p) == 0x20: p += 1
        # 기대: 각 줄은 2바이트 경계에서 끝나고, 폭 ≤ 260(넘는 낱말 하나 예외)
        for ln in lines:
            i = 0; w = 0; ok = True
            while i < len(ln):
                ch = ln[i]
                if kocodec.LEAD0 <= ch < kocodec.LEAD0 + codec.nlead:
                    if i + 1 >= len(ln): ok = False
                    w += 12; i += 2
                else:
                    w += wfull(ch) if ch >= 0x20 else 0; i += 1
            if not ok: bad += 1
            print('%s %3d px %s' % ('  ' if ok else '★', w, codec_decode(codec, ln)))
        print()
    print('문제', bad)


def codec_decode(codec, b):
    out = ''; i = 0
    while i < len(b):
        ch = b[i]
        if kocodec.LEAD0 <= ch < kocodec.LEAD0 + codec.nlead and i + 1 < len(b):
            t = b[i + 1] - 0x21 - (1 if b[i + 1] > 0x88 else 0)          # 뒤 바이트 0x88(커서) 제외
            out += codec.chars[(ch - kocodec.LEAD0) * kocodec.NT + t]; i += 2
        else:
            out += chr(ch) if 0x20 <= ch < 0x7F else '{%02X}' % ch; i += 1
    return out


if __name__ == '__main__':
    main()
