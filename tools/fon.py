# -*- coding: utf-8 -*-
"""FON v3 글꼴 읽기 — 'FONT' u16 3, u16 글자 수(코드 0x20~), u8 높이 +8, +0x14 u32 표 위치(파일 기준; 적재 뒤 절대 주소로 고쳐짐)
  표 = 4 B 머리 + u16×n(글리프 레코드 위치, 파일 기준). 레코드 = u16 폭(px), u16 간격, 4비트 행(폭/2 B × 높이; 왼쪽 픽셀 = 상위 니블)
  python tools/fon.py <파일> [문자들] → 글리프 그림(텍스트)"""
import struct, sys


def load(d):
    n = struct.unpack_from('>H', d, 6)[0]; h = d[8]; tab = struct.unpack_from('>I', d, 0x14)[0]
    gl = []
    for i in range(n):
        o = struct.unpack_from('>H', d, tab + 4 + 2 * i)[0]
        w, sp = struct.unpack_from('>HH', d, o)
        rows = []
        for y in range(h):
            r = d[o + 4 + y * (w // 2): o + 4 + (y + 1) * (w // 2)]
            px = []
            for b in r: px += [b >> 4, b & 15]
            rows.append(px)
        gl.append((w, sp, rows, o))
    return {'n': n, 'h': h, 'tab': tab, 'gl': gl, 'hdr': d[:0x16]}


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    f = load(open(sys.argv[1], 'rb').read())
    print('글자', f['n'], '높이', f['h'], '표', hex(f['tab']), 'hdr', f['hdr'].hex(' '))
    for ch in (sys.argv[2] if len(sys.argv) > 2 else 'Hgy'):
        w, sp, rows, o = f['gl'][ord(ch) - 0x20]
        print(repr(ch), 'w', w, 'sp', sp, 'at', hex(o))
        for r in rows: print('  ' + ''.join('.123456789ABCDEF'[p] for p in r))
