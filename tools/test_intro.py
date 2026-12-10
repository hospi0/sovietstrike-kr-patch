# -*- coding: utf-8 -*-
"""작전 소개 화면 타자기(0x0601C5D0) 흉내 — intro1 스테이트(한글 팩·실행 중 패치가 이미 올라간 실기 메모리) 위에서
  기록 구조체 *(0x060703A0): +4 글자 번호, +5 문장 길이, +6 x, +8 y, +0xA 줄 번호, +0x10.. 줄별 문장 번호(u32)
  줄마다 글자 번호 0..길이−1 로 한 번씩 부름(게임은 프레임마다 한 글자) → 깨끗한 프레임버퍼(512×256 16비트)에 그린 결과
  → work/check/intro_sim.png (4배)
  python tools/test_intro.py [--state 파일 --mem 이름]"""
import os, sys, struct, argparse
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, r'C:\claude\project\df2-kr-patch\tools')
import sh2sim
import numpy as np
from PIL import Image

STOP = 0x0600FFFE


def mem(name, pack_over=None):
    M = sh2sim.Mem()
    d = os.path.join(ROOT, 'work', 'mem', name)
    H = bytearray(open(os.path.join(d, 'WorkRAMH.bin'), 'rb').read())
    M.map(0x06000000, H)
    M.map(0x00200000, bytearray(open(os.path.join(d, 'WorkRAML.bin'), 'rb').read()))
    M.map(0x25E00000, bytearray(open(os.path.join(d, 'VDP2_VRAM.bin'), 'rb').read()))
    M.map(0x25C00000, bytearray(open(os.path.join(d, 'VDP1_VRAM.bin'), 'rb').read()))
    M.map(0x25C80000, bytearray(0x40000))
    fb = M._find(0x25C80000)[0]                          # map 은 사본을 만든다 → 실제 버퍼
    fbs = [fb, bytearray(0x40000)]
    def swap_fb(k):                                       # 0x25C80000 자리의 버퍼를 k 번으로 갈아 끼움
        for n, (base, buf) in enumerate(M.regions):
            if base == 0x25C80000: M.regions[n] = (base, fbs[k])
    M.swap_fb = swap_fb; M.fbs = fbs
    M.map(0xFFFFFE00, bytearray(0x200))
    return M, fb


def load_new(M, at=0x060F0000):
    """새 work/build/STRKTEXT.IDF 를 HighRAM 에 핸들째 올리고 디스크 적재 스텁(EXE_PATCH) 반환 직후부터 실행 → 팩 init(패치 적용)"""
    import kopack
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    hd = at; fa = at + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    base_off, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + base_off, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, STOP)
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E
    c.run(STOP)
    assert M.r32(0x060678E4) == hd
    for dst, ln, pre, lab, post in kopack.run_patches():
        got = bytes(M.r8(dst + k) for k in range(ln))
        assert got[:len(pre)] == pre, hex(dst)
    print('새 팩 적재·패치 %d곳 확인' % len(kopack.run_patches()))


def call(M, pc, regs=None):
    sp = 0x06003F00
    rr = dict(regs or {}); rr[15] = sp
    c = sh2sim.CPU(M, pc, rr, stack_top=sp); c.pr = STOP
    return c.run(STOP)


def run(M, fb, out):
    rec = M.r32(0x060703A0)
    M.w8(0x06068419, 0)                                   # 글자 소리 깃발 끔(소리 함수 안 부르게)
    nl = 0
    while M.r32(rec + 0x10 + 4 * nl) != 0xFFFFFFFF and nl < 8: nl += 1
    ids = [M.r32(rec + 0x10 + 4 * k) for k in range(nl)]
    print('기록 %08X 줄 %d 문장 %s x %d y %d' % (rec, nl, ids, M.r16(rec + 6), M.r16(rec + 8)))
    h = M.r32(0x060678E4)
    for ln, sid in enumerate(ids):
        # 문장 길이: 조회 함수로 꺼낸 문자열의 바이트 수 (게임은 +5 에 둠)
        base = M.r32(h); tab = M.r32(h + 12)
        off = M.r32(tab + 8 * sid)
        s = bytearray()
        while M.r8(base + off + len(s)): s.append(M.r8(base + off + len(s)))
        M.w16(rec + 0xA, ln); M.w8(rec + 5, len(s))
        for i in range(len(s)):
            M.w8(rec + 4, i)
            for k in (0, 1):                              # 실기 = 프레임버퍼 두 장 번갈아(지우기 위치가 두 프레임 전 커서) → 글자마다 두 장에 한 번씩
                M.swap_fb(k)
                call(M, 0x0601C5D0)
        print('줄 %d 문장 %d: %s' % (ln, sid, s.hex(' ')))
    p = np.concatenate([np.frombuffer(bytes(b), '>u2').reshape(256, 512).astype(int) for b in M.fbs], 1)   # 버퍼 0 | 버퍼 1
    ys, xs = np.nonzero(p)
    print('그린 화소', len(xs), (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None)
    rgb = np.stack([(p & 31) << 3, ((p >> 5) & 31) << 3, ((p >> 10) & 31) << 3], -1).astype('u1')
    if len(xs):
        xs0 = xs % 512; y0, y1, x0, x1 = max(0, ys.min() - 4), ys.max() + 5, max(0, xs0.min() - 4), xs0.max() + 5
        sep = np.full((2, x1 - x0, 3), 255, 'u1')
        crop = np.concatenate([rgb[y0:y1, x0:x1], sep, rgb[y0:y1, 512 + x0:512 + x1]])     # 위 = 버퍼 0, 아래 = 버퍼 1
        Image.fromarray(crop).resize((crop.shape[1] * 4, crop.shape[0] * 4), Image.NEAREST).save(out)
        print('→', os.path.relpath(out, ROOT))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(); ap.add_argument('--mem', default='i1'); ap.add_argument('--out', default='intro_sim.png'); ap.add_argument('--new', action='store_true')
    a = ap.parse_args()
    M, fb = mem(a.mem)
    if a.new: load_new(M)
    run(M, fb, os.path.join(ROOT, 'work', 'check', a.out))
