# -*- coding: utf-8 -*-
"""Strike Files 자막 흉내 검산(2번 스테이트: 클립 0, 소비 바이트 0x19E00 ≈ 9.8초)
  팩 init 후 Strike Files 단계 함수 0x060164BC 를 실제로 1회 실행 → 글자 층(VDP1 VRAM 0x25C10080) 자막 구역 그림
  재생 위치를 바꿔(+0x40) 다른 자막·빈틈(지우기)도 확인. → work/check/sub_sim.png
  python tools/test_sub.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import test_poc, kopack
import numpy as np
from PIL import Image


def layer(M):
    v = bytes(M._find(0x25C00000)[0])
    p = np.frombuffer(v[0x10080:0x10080 + 320 * 240 * 2], '>u2').reshape(240, 320).astype(int)
    rgb = np.stack([(p & 31) << 3, ((p >> 5) & 31) << 3, ((p >> 10) & 31) << 3], -1).astype('u1')
    rgb[p == 0] = (40, 0, 40)
    return rgb


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    M = test_poc.setup()
    shots = []
    for sec in (9.8, 20.0, 22.5, 60.0):
        M.w32(0x06075838, int(sec * 10800))
        c, n = test_poc.call(M, 0x060164BC, {})
        print('%.1f초: %d 단계' % (sec, n))
        shots.append(layer(M)[120:240, 0:320])
    img = np.concatenate(shots, 0)
    out = os.path.join(test_poc.ROOT, 'work', 'check', 'sub_sim.png')
    Image.fromarray(img).resize((img.shape[1] * 3, img.shape[0] * 3), Image.NEAREST).save(out)
    print('→', out)


if __name__ == '__main__':
    main()
