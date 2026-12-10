# -*- coding: utf-8 -*-
r"""WLD 안 음성 파일 넓게 훑기 (2026-12-09) — 머리 (u16 번호, u16 머리 길이=8+6n, u16 자료 길이, u16 조각 수 n) + 조각 (u16 율, 0x6868·0x685C·0x685A(12-10 추가), u16 시작)
  조건 완화: n 1~64 · 율 20~250 · 시작 0 부터 늘어남 · 시작 < 자료 길이  → work/voice/wld_scan.tsv (id fid n rate tot starts)"""
import sys, struct, glob, os, re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def scan(d):
    I = sorted(set(m.start() for mk in (b'\x68\x68', b'\x68\x5C', b'\x68\x5A') for m in re.finditer(re.escape(mk), d)))
    for i in I:
        x = i - 10
        if x >= 0 and x % 2 == 0:
            fid, hl, tot, n = struct.unpack_from('>HHHH', d, x)
            if 1 <= n <= 64 and hl == 8 + 6 * n and 0 < tot < 0x10000 and x + hl + tot <= len(d):
                E = [struct.unpack_from('>HHH', d, x + 8 + 6 * k) for k in range(n)]
                st = [e[2] for e in E]
                if all(e[1] in (0x6868, 0x685C, 0x685A) and 20 <= e[0] <= 250 for e in E) and st[0] == 0 and st == sorted(st) and st[-1] < tot:
                    yield x, fid, n, E, tot
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    out = ['id\tfid\tn\trates\ttot\tstarts']
    for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'disc0', 'WORLDS', '*.WLD'))):
        d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]; c = 0
        for x, fid, n, E, tot in scan(d):
            out.append('%s@%X\t%02X\t%d\t%s\t%d\t%s' % (nm, x, fid, n, ','.join(str(e[0]) for e in E), tot, ','.join(str(e[2]) for e in E))); c += 1
        print(nm, c)
    open(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'), 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')
    print('합', len(out) - 1)
