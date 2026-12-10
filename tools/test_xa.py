# -*- coding: utf-8 -*-
"""지도 화면 .xa 무전 자막 흉내 검산 (2026-12-09, docs §19)
  스테이트 1(SMFD, 글자 층 0x25E60000 8비트) + 새 팩 init(test_vid.setup) →
  ① xa_open(0x06046318 리터럴): R13 = 클립, R4 = 핸들 → 파일 흉내로 읽기, 레지스터·R4 보존
  ② xa_frame(0x060125B8 리터럴): 원 0x060121CC 는 흉내(빈 함수), 표시 0x06067BD4=1·상태 2·위치(0x06075838) 바꿔 가며
  → work/check/xa_sim.png (글자 층 흑백)
  python tools/test_xa.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kopack, kocodec, test_vid
import numpy as np
from PIL import Image

LAYER = 0x25E60000


def layer(M):
    return np.array([[M.r8(LAYER + y * 320 + x) for x in range(320)] for y in range(240)], 'u1')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    codec = kocodec.Codec()
    M = test_vid.setup()
    vt, f = kopack.vid_subs(codec)
    kopack.XA_TAB, kv = kopack.xa_subs(codec, f)
    assert test_vid.KV[:len(kv)] == kv, 'G_DBGFON.FON 이 현재 빌드와 다름(앞부분 = 영상·xa, 뒤 = WLD 작전 묶음 12-09)'
    xo = M.r32(0x06046318); xf = M.r32(0x060125B8)
    print('xa_open %08X  xa_frame %08X' % (xo, xf))
    test_vid.STUBS[0x06006730] = lambda c: None
    test_vid.STUBS[0x060121CC] = lambda c: c.r.__setitem__(0, 0x1234)
    orig = layer(M)
    shots = [orig]
    tab = {k: (o, s) for k, o, s in kopack.XA_TAB}
    picks = [kopack.XA_TAB[0][0], 238 if 238 in tab else kopack.XA_TAB[1][0]]
    # 쪽 나눔(6줄 넘침) 클립 하나
    for k, o, s in kopack.XA_TAB:
        b = kv[o:o + s]
        if b[struct.unpack_from('>H', b, 6)[0]] >= 4: picks.append(k); break
    for k in picks:
        test_vid.IO.clear()
        c = test_vid.call(M, xo, {4: 0x4444, 13: k, 8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC})
        assert c.r[15] == 0x06003F00 and c.r[4] == 0x4444
        assert [c.r[j] for j in range(8, 14)] == [0x88, 0x99, 0xAA, 0xBB, 0xCC, k], 'xa_open 레지스터'
        o, s = tab[k]
        assert test_vid.IO['seek'] == o & ~2047 and test_vid.IO['read'] == (o & ~2047, o % 2048 + s), test_vid.IO
        b = kv[o:o + s]; ents = []; i = 2
        while struct.unpack_from('>H', b, i)[0] != 0xFFFF: ents.append(struct.unpack_from('>HHH', b, i)); i += 6
        M.w8(0x06067BD4, 1); M.w32(0x0607583C, 2)
        for tu in ((ents[0][0] + ents[0][1]) // 2, (ents[1][0] + ents[1][1]) // 2 if len(ents) > 1 else None, ents[-1][1] + 3):
            if tu is None: continue
            M.w32(0x06075838, tu * kopack.XA_U + 100)
            tg = [M.r32(0x0607005C + 4 * j) for j in range(6)]
            c = test_vid.call(M, xf, {8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC, 13: 0xDD, 14: 0xEE})
            assert c.r[15] == 0x06003F00 and c.r[0] == 0x1234, '스택·R0'
            assert [c.r[j] for j in range(8, 15)] == [0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE], 'xa_frame 레지스터'
            assert [M.r32(0x0607005C + 4 * j) for j in range(6)] == tg
            L = layer(M)
            d = np.argwhere(L != orig)
            if len(d): assert d[:, 0].min() >= kopack.XA_CY0 and d[:, 0].max() < kopack.XA_CY1 and d[:, 1].min() >= kopack.XA_CX0 and d[:, 1].max() < kopack.XA_CX1, '사각 밖 바뀜'
            print('클립 %03d 시각 %.1f s → 바뀐 화소 %d' % (k, tu * kopack.XA_U / 10800, len(d)))
            shots.append(L)
        # 표시 꺼짐 → 지움
        M.w8(0x06067BD4, 0)
        test_vid.call(M, xf, {})
    img = np.concatenate([np.concatenate(shots[i:i + 3] + [np.zeros_like(orig)] * (3 - len(shots[i:i + 3])), 1) for i in range(0, len(shots), 3)], 0)
    img = np.where(img > 0, 255, 30).astype('u1')
    out = os.path.join(ROOT, 'work', 'check', 'xa_sim.png')
    Image.fromarray(img).save(out); print('→', out)


if __name__ == '__main__':
    main()
