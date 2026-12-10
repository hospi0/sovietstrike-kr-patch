# -*- coding: utf-8 -*-
"""게임 중 무전 자막 흉내 검산 (2026-12-09) — 게임 중 스테이트 rg(work/states/radio_game.state) 위에서
  새 팩 init → xa_open(R13 = 클립, 파일 I/O 흉내) → XA 상태 2·위치 설정 → xg_tick(게임 주 루프 리터럴 0x06020A68) 실행
  → HUD 비트맵(대상 0x0607005C = 0x25E60000 모드 8) 아래쪽 그림 → work/check/xg_sim.png
  쪽 바뀜·끝난 뒤 지움·레지스터 보존·대상 구조체 그대로 확인.
  python tools/test_xg.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, r'C:\claude\project\df2-kr-patch\tools')
import sh2sim, kopack, test_poc, test_vid
import numpy as np
from PIL import Image

LOAD_AT = 0x060D5240


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    M, _ = test_poc.mem_from_state('rg', os.path.join(ROOT, 'work', 'states', 'radio_game.state'))
    exe = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()
    for a in range(0x06004000, 0x06004000 + len(exe), 4):          # 코드 = 디스크 원본(옛 팩 패치 걷어냄)
        M.w32(a, struct.unpack_from('>I', exe, a - 0x06004000)[0])
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    hd = LOAD_AT; fa = hd + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    bo, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + bo, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, test_poc.STOP)
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E; c.run(test_poc.STOP)
    xo = M.r32(0x06046318); xg = M.r32(0x06020A68)
    assert xg > LOAD_AT and xo > LOAD_AT, '리터럴 패치'
    print('xa_open %08X  xg_tick %08X' % (xo, xg))
    test_vid.STUBS[0x06006730] = lambda c: None          # xa_open 꼬리 JMP 대상
    def f10c(c): c.r[0] = 0x1234                         # 원 함수 = R0 돌려줌
    test_vid.STUBS[0x0601D46C] = f10c
    tgt0 = [M.r32(0x0607005C + 4 * j) for j in range(6)]
    base = tgt0[0]; W = M.r16(0x0607005C + 10)
    print('대상 %08X 폭 %d 모드 %d' % (base, W, M.r16(0x0607005C + 14)))
    import kocodec
    codec = kocodec.Codec()
    kopack.VID_TAB, kv = kopack.vid_subs(codec)
    kopack.XA_TAB, kv = kopack.xa_subs(codec, kv)
    assert test_vid.KV[:len(kv)] == kv, 'G_DBGFON.FON 이 현재 빌드와 다름(앞부분 = 영상·xa, 뒤 = WLD 작전 묶음 12-09)'
    shots = []
    for clip in (200, 300):
        test_vid.IO.clear()
        c = test_vid.call(M, xo, {13: clip})
        # 덩이 머리로 줄 시각 고르기
        vb = None
        for k, o, s in kopack.XA_TAB:
            if k == clip: vb = kv[o:o + s]
        ents = []; i = 2
        while struct.unpack_from('>H', vb, i)[0] != 0xFFFF: ents.append(struct.unpack_from('>HHH', vb, i)); i += 6
        for u in ((ents[0][0] + ents[0][1]) // 2, (ents[1][0] + ents[1][1]) // 2 if len(ents) > 1 else ents[0][0], ents[-1][1] + 3):
            M.w32(0x0607583C, 2); M.w32(0x06075838, u * 1024 + 512)
            c = test_vid.call(M, xg, {8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC, 13: 0xDD, 14: 0xEE})
            assert c.r[0] == 0x1234, 'R0(원 함수 반환) 보존'
            assert [c.r[j] for j in range(8, 15)] == [0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE], '레지스터 보존'
            assert c.r[15] == 0x06003F00, '스택'
            assert [M.r32(0x0607005C + 4 * j) for j in range(6)] == tgt0, '대상 구조체'
            p = np.array([[M.r8(base + y * W + x) for x in range(320)] for y in range(150, 240)], int)
            ink = [y + 150 for y in range(p.shape[0]) if (p[y] != 0).any()]
            print('클립 %d 단위 %d → 잉크 행 %s' % (clip, u, (ink[0], ink[-1]) if ink else '-'))
            from collections import Counter
            if ink and max(ink) >= kopack.XG_CY0: assert (M.r32(0x25F007E8), M.r32(0x25F007EC), M.r32(0x25F007F0)) == (0x80FFFFFF, 0x80000000, 0x80202020), 'CRAM 흰색·검정·받침'
            print('   띠(193~216) 색 번호', Counter(p[43:67].ravel().tolist()).most_common(5))
            sub_rows = [y + 150 for y in range(p.shape[0]) if y + 150 >= 182 and (p[y] != 0).any()]
            assert not sub_rows or (min(sub_rows) >= kopack.XG_CY0 and max(sub_rows) < kopack.XG_CY1), ('자막이 띠 밖', sub_rows[:2], sub_rows[-2:])
            cr = open(os.path.join(ROOT, 'work', 'mem', 'rg', 'CRAM.bin'), 'rb').read()
            pal = np.array([[(v & 31) * 8, (v >> 5 & 31) * 8, (v >> 10 & 31) * 8] for v in (int.from_bytes(cr[2 * i:2 * i + 2], 'big') for i in range(256))], 'u1')
            img = np.where((p > 0)[..., None], pal[p], np.array([90, 120, 90], 'u1'))   # 0 = 투명(아래 지형 대신 초록 회색)
            shots.append(img.astype('u1'))
    img = np.concatenate(shots, 0)
    out = os.path.join(ROOT, 'work', 'check', 'xg_sim.png')
    Image.fromarray(img).resize((640, img.shape[0] * 2), Image.NEAREST).save(out)
    print('→', out)


def test_vid_sym(M, a, name):
    return 0


if __name__ == '__main__':
    main()
