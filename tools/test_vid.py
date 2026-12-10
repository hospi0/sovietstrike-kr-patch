# -*- coding: utf-8 -*-
"""동영상 자막 흉내 검산 (2026-12-09, docs §16)
  스테이트 1(SMFD 화면) 메모리에 새 STRKTEXT 팩을 올려 init(디스크 스텁부터 실제 실행) →
  ① vid_pos: 영상 준비 리터럴(0x06007454 = 0x06007390 갈래)에 꽂힌 주소를 R4=자원, R5=영상 번호로 실행.
     파일 열기/옮기기/읽기/닫기(0x0603EAC8/EC2C/EDE4/E5B0)는 흉내 함수(G_DBGFON.FON 이름 확인, 바이트 복사).
  ② vid_frame: 가짜 구조체(갈래별 +0x36~+0x40)·가짜 k3Wl 덩이(폭·높이·프레임 번호)로 실행. 원 디코드(0x060095C4)는
     영상 사각형을 시험 무늬로 채우는 흉내 → 그 뒤 자막이 찍힘. 레지스터 R8~R14·스택 균형·대상 구조체 복원 검사.
  → work/check/vid_sim.png
  python tools/test_vid.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import sh2sim, kopack, kocodec, test_poc
import numpy as np
from PIL import Image

STOP = test_poc.STOP
LOAD_AT = 0x060D5240                     # s1 HighRAM 빈 블록 시작
KV = open(os.path.join(ROOT, 'work', 'build', kopack.VID_FILE_NAME), 'rb').read()
IO = {}


class SimCPU(sh2sim.CPU):
    """게임 함수 몇 개를 파이썬 흉내로 바꿔 실행"""
    def step(self):
        f = STUBS.get(self.pc)
        if f:
            f(self); self.pc = self.pr; return
        super().step()


def cstr(M, a):
    b = bytearray()
    while M.r8(a): b.append(M.r8(a)); a += 1
    return bytes(b)


def s_open(c):
    IO['name'] = cstr(c.m, c.r[4]); IO['dir'] = c.r[5]; IO['pos'] = 0; c.r[0] = 2; IO['opened'] = IO.get('opened', 0) + 1


def s_seek(c):
    assert c.r[4] == 2; IO['pos'] = c.r[5] & ~2047; IO['seek'] = c.r[5]; c.r[0] = 0     # 실기: 섹터 단위로 내림(open1.state 확인)


def s_read(c):
    assert c.r[4] == 2
    for k in range(c.r[6]): c.m.w8(c.r[5] + k, KV[IO['pos'] + k])
    IO['read'] = (IO['pos'], c.r[6]); c.r[0] = c.r[6]


def s_close(c):
    assert c.r[4] == 2; IO['closed'] = IO.get('closed', 0) + 1


def s_decode(c):
    """원 디코드 흉내: 영상 사각형을 무늬로(밝은 하늘·어두운 땅) 채움"""
    M = c.m; st = c.r[4]; ch = c.r[5]
    W = M.r16(st + 0x38); xo = M.r16(st + 0x3A); yo = M.r16(st + 0x3C); base = M.r32(st + 0x40) | 0x20000000
    w = M.r16(ch + 8); h = M.r16(ch + 10)
    H = M.r16(st + 0x36)
    if H < h: h -= (h - H) // 16 * 8                   # 실제 디코더 자름 규칙(open1 스테이트 흉내로 잰 것)
    IO['dec_rows'] = h
    for y in range(h):
        for x in range(w):
            r = (x * 31 // max(w - 1, 1)); g = 31 if y < h // 2 else 8; b = (y * 31 // max(h - 1, 1))
            M.w16(base + ((yo + y) * W + xo + x) * 2, 0x8000 | (b << 10) | (g << 5) | r)


STUBS = {0x0603EAC8: s_open, 0x0603EC2C: s_seek, 0x0603EDE4: s_read, 0x0603E5B0: s_close, 0x060095C4: s_decode}


def call(M, pc, regs, sp=0x06003F00):
    rr = dict(regs); rr[15] = sp
    c = SimCPU(M, pc, rr, stack_top=sp); c.pr = STOP
    c.run(STOP)
    return c


def setup():
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    M, _ = test_poc.mem_from_state('s1', os.path.join(ROOT, 'work', 'states', '1.state'))
    exe = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()
    for a in range(0x06004000, 0x06004000 + len(exe), 4):          # 코드 = 디스크 원본
        M.w32(a, struct.unpack_from('>I', exe, a - 0x06004000)[0])
    hd = LOAD_AT; fa = LOAD_AT + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    base_off, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + base_off, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, STOP)
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E
    c.run(STOP)
    assert c.r[15] == sp + 4
    for dst, ln, pre, lab, post in kopack.run_patches():
        if ln == 4 and not pre:
            assert M.r32(dst) > LOAD_AT, ('리터럴 패치 안 됨', hex(dst))
    return M


def fake(M, kind, frame, idx_dims):
    """갈래별 구조체·덩이 → (구조체, 덩이)"""
    st, ch = 0x06003A00, 0x06003C00
    for k in range(0, 0x70, 4): M.w32(st + k, 0)
    w, h = idx_dims
    if kind == 'fb':          # 0x06007390/0x060079B0: VDP1 FB 폭 512, 320×240 가운데
        W, H, xo, yo, base = 0x200, 0x100, (320 - w) // 2, (240 - h) // 2, 0x05C80000
    else:                     # 0x06007710/0x060070FC: 버퍼 = 영상 크기
        W, H, xo, yo, base = w, h, 0, 0, 0x25E20000
    M.w16(st + 0x36, H); M.w16(st + 0x38, W); M.w16(st + 0x3A, xo); M.w16(st + 0x3C, yo); M.w32(st + 0x40, base)
    M.w32(ch, 0x6B33576C); M.w32(ch + 4, 0x100); M.w16(ch + 8, w); M.w16(ch + 10, h); M.w32(ch + 12, frame)
    return st, ch, (W, H, xo, yo, base | 0x20000000)


def shot(M, geo, w, h):
    W, H, xo, yo, base = geo
    p = np.array([[M.r16(base + ((yo + y) * W + xo + x) * 2) for x in range(w)] for y in range(h)], int)
    return np.stack([(p & 31) << 3, ((p >> 5) & 31) << 3, ((p >> 10) & 31) << 3], -1).astype('u1')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    codec = kocodec.Codec()
    M = setup()
    kopack.VID_TAB, kv = kopack.vid_subs(codec)
    assert KV[:len(kv)] == kv, 'G_DBGFON.FON 이 현재 빌드와 다름'   # 뒤에 .xa 무전 덩이가 붙음
    vp = M.r32(0x06007454); vf = M.r32(0x06008340)
    print('vid_pos %08X  vid_frame %08X' % (vp, vf))
    dims = kopack.vid_dims(); rows = kopack.vid_rows()
    # 시험 영상: 무전(224×160) 둘 + 320×224 하나
    picks = []
    for k in sorted(rows):
        if dims[k] == (224, 160) and len([p for p in picks if dims[p] == (224, 160)]) < 2: picks.append(k)
        if dims[k] == (320, 224) and not [p for p in picks if dims[p] == (320, 224)]: picks.append(k)
    # 4줄 넘는(쪽 나눔) 문장이 있는 영상도
    for k in sorted(rows):
        if any(len(kopack.wrap_px(codec, v, dims[k][0] - 16)) > 3 for a, b, v in rows[k]): picks.append(k); break
    shots = []
    for k in picks:
        IO.clear()
        sp = 0x06003F00
        c = call(M, vp, {4: M.r16(0x06075A28), 5: k, 6: 0x1111, 7: 0x2222, 8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB})
        assert c.r[15] == sp, '스택'
        assert (c.r[6], c.r[7], c.r[8], c.r[9], c.r[10], c.r[11]) == (0x1111, 0x2222, 0x88, 0x99, 0xAA, 0xBB), 'vid_pos 레지스터 보존'
        assert IO['name'] == kopack.VID_FILE_NAME.encode() and IO['opened'] == 1 and IO['closed'] == 1, IO
        off, sz = kopack.VID_TAB[k]
        assert IO['seek'] == off & ~2047 and IO['read'] == (off & ~2047, off % 2048 + sz), (IO, off, sz)
        vbuf = None
        # 자막 있는 프레임 고르기: 첫 줄 가운데, 쪽 나눔 영상은 둘째 쪽까지
        blob = KV[off:off + sz]
        ents = []
        i = 2
        while struct.unpack_from('>H', blob, i)[0] != 0xFFFF:
            ents.append(struct.unpack_from('>HHH', blob, i)); i += 6
        frames = [(ents[0][0] + ents[0][1]) // 2]
        multi = [e for e in ents if blob[e[2]] == 3]
        if multi: frames.append((multi[0][0] + multi[0][1]) // 2)
        frames.append(ents[-1][1] + 5)                       # 끝난 뒤 = 자막 없음
        for fr in frames:
            kind = 'fb' if dims[k] == (224, 160) else 'buf'
            st, ch, geo = fake(M, kind, fr, dims[k])
            tgt0 = [M.r32(0x0607005C + 4 * j) for j in range(6)]
            H0 = M.r16(st + 0x36)
            c = call(M, vf, {4: st, 5: ch, 8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC, 13: 0xDD, 14: 0xEE})
            assert c.r[15] == sp, '스택'
            assert [c.r[j] for j in range(8, 15)] == [0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE], 'vid_frame 레지스터 보존'
            assert [M.r32(0x0607005C + 4 * j) for j in range(6)] == tgt0, '대상 구조체 복원'
            assert M.r16(st + 0x36) == H0, '+0x36 높이 복원'
            print('   디코더가 쓴 줄 %d / %d' % (IO['dec_rows'], dims[k][1]))
            img = shot(M, geo, *dims[k])
            W_, H_, xo_, yo_, base_ = geo
            band = [M.r16(base_ + ((yo_ + y) * W_ + xo_ + x) * 2) for y in range(dims[k][1] - 40, dims[k][1]) for x in range(dims[k][0])]
            print('   띠 아래 40줄 투명(0) 화소 %d' % band.count(0))     # 12-09 실기: 0 = 투명 → 옛 프레임버퍼가 비침
            print('영상 %03d %s 프레임 %d' % (k, dims[k], fr))
            canvas = np.full((224, 320, 3), 40, 'u1'); canvas[:img.shape[0], :img.shape[1]] = img
            shots.append(canvas)
    rowsimg = [np.concatenate(shots[i:i + 3] + [np.full((224, 320, 3), 40, 'u1')] * (3 - len(shots[i:i + 3])), 1) for i in range(0, len(shots), 3)]
    img = np.concatenate(rowsimg, 0)
    out = os.path.join(ROOT, 'work', 'check', 'vid_sim.png')
    Image.fromarray(img).resize((img.shape[1] * 2, img.shape[0] * 2), Image.NEAREST).save(out)
    print('→', out)


if __name__ == '__main__':
    main()
