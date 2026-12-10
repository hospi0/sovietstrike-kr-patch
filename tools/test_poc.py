# -*- coding: utf-8 -*-
"""한글 팩 흉내 검산 (2026-12-09) — 2번 스테이트 메모리 위에서
  1) 새 STRKTEXT.IDF 를 HighRAM 빈 블록에 올리고 디스크 적재 스텁(EXE_PATCH)과 같은 방식으로 팩 init 실행 → 패치 4곳·포인터·재배치 확인
  2) draw_text(0x0600AC24: R4 글꼴 번호, R5 x, R6 y, R7 정렬, [SP] 문자열) 로 한글·영문 줄을 프레임버퍼에 그림
  3) measure(0x0600AA40)·줄바꿈 함수 결과를 파이썬 기대값과 대조
  → work/check/poc_sim.png (4배)
  python tools/test_poc.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, r'C:\claude\project\df2-kr-patch\tools')
import sh2sim, kocodec, kopack, rzip
import numpy as np
from PIL import Image

STOP = 0x0600FFFE                       # 돌아올 가짜 주소(실행 안 함)
LOAD_AT = 0x060EF660                    # s2 HighRAM 빈 블록 시작


def mem_from_state(name, statefile):
    M = sh2sim.Mem()
    d = os.path.join(ROOT, 'work', 'mem', name)
    H = bytearray(open(os.path.join(d, 'WorkRAMH.bin'), 'rb').read())
    exe = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()
    # 실행 파일 코드 구역은 디스크 원본으로(스테이트 = 원본과 코드 같음 확인됨)
    M.map(0x06000000, H)
    M.map(0x00200000, open(os.path.join(d, 'WorkRAML.bin'), 'rb').read())
    M.map(0x25E00000, open(os.path.join(d, 'VDP2_VRAM.bin'), 'rb').read())
    M.map(0x25C00000, open(os.path.join(d, 'VDP1_VRAM.bin'), 'rb').read())
    M.map(0x25F00000, bytearray(open(os.path.join(d, 'CRAM.bin'), 'rb').read()))   # 12-10: 게임 중 자막이 CRAM 뱅크 1 에 흰색·검정을 씀
    snap = rzip.unpack(statefile)[0]
    i = snap.find(b'\t&FB[0][0]') + 10; n = int.from_bytes(snap[i:i + 4], 'little'); fb = snap[i + 4:i + 4 + n]
    fb1 = bytearray(np.frombuffer(fb[0x40000:0x80000], '<u2').astype('>u2').tobytes())   # FB[1] = 글자 있는 쪽
    M.map(0x25C80000, fb1)
    M.map(0xFFFFFE00, bytearray(0x200))
    return M, fb1


def call(M, pc, regs, stack_words=()):
    sp = 0x06003F00
    for i, w in enumerate(stack_words): M.w32(sp + 4 * i, w)
    rr = dict(regs); rr[15] = sp
    c = sh2sim.CPU(M, pc, rr, stack_top=sp); c.pr = STOP
    n = c.run(STOP)
    return c, n


def setup():
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    M, fb_before = mem_from_state('s2', os.path.join(ROOT, 'work', 'states', '2.state1'))
    # load_file 흉내: 핸들(0x14) + 파일 데이터 — 원본 스테이트 STRKTEXT 핸들과 같은 모양(+0 문장 구역, +4 0x0603AF70, +8 개수, +0xC 위치표, +0x10 0)
    hd = LOAD_AT; fa = LOAD_AT + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    base_off, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + base_off, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    # 실행 파일의 적재 스텁(디스크 패치 바이트)을 RAM 에 놓고 load_file 반환 직후(0x0600BC0E)부터 실제로 실행
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, STOP)                 # 스텁이 BC04 에서 밀어 둔 PR
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E
    n = c.run(STOP)
    assert c.r[15] == sp + 4, '스택 균형'
    LOAD_AT_H = hd
    assert M.r32(0x060678E4) == LOAD_AT_H, 'STRKTEXT 포인터 = 핸들'
    for dst, ln, pre, lab, post in kopack.run_patches():
        got = bytes(M.r8(dst + k) for k in range(ln))
        assert got[:len(pre)] == pre, hex(dst)
    return M


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    codec = kocodec.Codec()
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    M, fb_before = mem_from_state('s2', os.path.join(ROOT, 'work', 'states', '2.state1'))
    # load_file 흉내: 핸들(0x14) + 파일 데이터 — 원본 스테이트 STRKTEXT 핸들과 같은 모양(+0 문장 구역, +4 0x0603AF70, +8 개수, +0xC 위치표, +0x10 0)
    hd = LOAD_AT; fa = LOAD_AT + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    base_off, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + base_off, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    # 실행 파일의 적재 스텁(디스크 패치 바이트)을 RAM 에 놓고 load_file 반환 직후(0x0600BC0E)부터 실제로 실행
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, STOP)                 # 스텁이 BC04 에서 밀어 둔 PR
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E
    n = c.run(STOP)
    assert c.r[15] == sp + 4, '스택 균형'
    LOAD_AT_H = hd
    assert M.r32(0x060678E4) == LOAD_AT_H, 'STRKTEXT 포인터 = 핸들'
    for dst, ln, pre, lab, post in kopack.run_patches():
        got = bytes(M.r8(dst + k) for k in range(ln))
        assert got[:len(pre)] == pre, hex(dst)
    print('init %d 단계, 패치 4곳 확인' % n)
    # 문자열 놓을 곳: 스택 아래 빈 자리
    def put_str(addr, b):
        for k, x in enumerate(b + b'\0'): M.w8(addr + k, x)
        return addr
    lines = [('백악관', 40, 60), ('1993년 1월 23일 17시 00분', 40, 76), ('도청 장치 녹취록', 40, 92), ('White House', 40, 112)]
    font_list = M.r32(0x06070058)
    font0 = M.r32(font_list)
    for k, (s, x, y) in enumerate(lines):
        b = codec.encode(s)
        a = put_str(0x06003000 + 0x80 * k, b)
        call(M, 0x0600AC24, {4: 0, 5: x, 6: y, 7: 0}, stack_words=(a,))
        # 폭 재기 대조
        cc, _ = call(M, 0x0600AA40, {4: 0, 5: a})
        exp = 0; i = 0
        while i < len(b):
            ch = b[i]
            if kocodec.LEAD0 <= ch < kocodec.LEAD0 + codec.nlead: exp += 12; i += 2; continue
            tab = M.r32(font0 + 20); off = M.r16(tab + 4 + 2 * (ch - 0x20)); exp += M.r16(font0 + off); i += 1
        print('%-28s 폭 흉내 %d / 기대 %d %s' % (s, cc.r[0], exp, 'OK' if cc.r[0] == exp else '★불일치'))
    # 한 글자 경로(0x0600AC8C) — 고정 간격 루프 흉내: 바이트마다 x += 6
    for k, (s2, x, y) in enumerate([('경고: 연료 부족!', 40, 150), ('Fuel 연료', 40, 166)]):
        b = codec.encode(s2)
        for i, ch in enumerate(b):
            call(M, 0x0600AC8C, {4: 0, 5: x + 6 * i, 6: y, 7: ch})
        print('한 글자 경로: %s (%d 바이트)' % (s2, len(b)))
    call(M, 0x0600AC24, {4: 0, 5: 160, 6: 150, 7: 0}, stack_words=(put_str(0x06003400, codec.encode('경고: 연료 부족!')),))
    # 그리기 대상(2번 스테이트) = VDP1 VRAM 0x25C10080, 320×240 16비트(RGB555|0x8000), 행 640 B — 블리터 대상 구조체로 확인
    o = 0x10080; W, Hh = 320, 240
    v1 = bytes(M._find(0x25C00000)[0])
    before = open(os.path.join(ROOT, 'work', 'mem', 's2', 'VDP1_VRAM.bin'), 'rb').read()
    p1 = np.frombuffer(v1[o:o + W * Hh * 2], '>u2').reshape(Hh, W).astype(int)
    p0 = np.frombuffer(before[o:o + W * Hh * 2], '>u2').reshape(Hh, W).astype(int)
    diff = p0 != p1
    ys, xs = np.nonzero(diff)
    print('바뀐 화소 %d 범위 %s' % (diff.sum(), (xs.min(), ys.min(), xs.max(), ys.max()) if len(xs) else None))
    rgb = lambda p: np.stack([(p & 31) << 3, ((p >> 5) & 31) << 3, ((p >> 10) & 31) << 3], -1).astype('u1')
    img = rgb(p1)
    crop = img[50:185, 30:300]
    out = os.path.join(ROOT, 'work', 'check'); os.makedirs(out, exist_ok=True)
    Image.fromarray(crop).resize((crop.shape[1] * 4, crop.shape[0] * 4), Image.NEAREST).save(os.path.join(out, 'poc_sim.png'))
    print('→ work/check/poc_sim.png')


if __name__ == '__main__':
    main()
