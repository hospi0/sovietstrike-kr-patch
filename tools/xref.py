# -*- coding: utf-8 -*-
"""실행 파일 0.(적재 0x06004000) 에서 값 V 를 담은 리터럴 칸과, 그 칸을 읽는 mov.l @(disp,PC) 명령 주소 찾기
  python tools/xref.py 0x06075954 [...]"""
import os, struct, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B = 0x06004000
x = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()


def users(lit):
    out = []
    for pc in range(max(B, lit - 1024), lit, 2):
        w = struct.unpack_from('>H', x, pc - B)[0]
        if (w >> 12) == 0xD and ((pc & ~3) + 4 + (w & 0xFF) * 4) == lit: out.append(pc)
    return out


if __name__ == '__main__':
    for a in sys.argv[1:]:
        v = int(a, 16)
        for i in range(0, len(x) - 3, 2):
            if struct.unpack_from('>I', x, i)[0] == v:
                print('%s 리터럴 %08X ← %s' % (a, B + i, ' '.join('%08X' % u for u in users(B + i))))
