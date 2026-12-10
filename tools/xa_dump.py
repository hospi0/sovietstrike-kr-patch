# -*- coding: utf-8 -*-
"""ENG_XA.RES(TERF/SPXA) 음성 클립 → work/voice/xa/NNN.wav
  구조(2026-12-09 확인): TERF 머리 → +0x1000 색인 369×(시작, 크기) BE, 자료 = +0x2000 부터
  자료 = PS1 XA ADPCM 소리 묶음(128 B = 머리 16 + 4비트 224표본) 그대로(섹터 머리 없음).
  python tools/xa_dump.py [표본율=18900] [클립번호…]"""
import os, struct, sys, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K = [(0, 0), (60, 0), (115, -52), (98, -55), (122, -60)]


def clips(d):
    n = struct.unpack_from('>H', d, 0x32)[0] if d[0x2c:0x30] == b'SPXA' else 369
    return [struct.unpack_from('>II', d, 0x1000 + 8 * i) for i in range(n)]


def decode(b, stereo=False):
    """stereo=True → 짝수 단위 = 왼쪽, 홀수 = 오른쪽(채널마다 예측 이력 따로), 결과 = 좌우 섞임(interleave)"""
    ch = [[], []]; hist = [[0, 0], [0, 0]]
    for g in range(0, len(b) - 127, 128):
        G = b[g:g + 128]
        for u in range(8):
            c = (u & 1) if stereo else 0
            hdr = G[4 + u]
            sh = hdr & 15; f = (hdr >> 4) & 7
            if f > 4: f = 0
            k0, k1 = K[f]; o1, o2 = hist[c]
            for s in range(28):
                byte = G[16 + s * 4 + (u >> 1)]
                nib = (byte >> 4) if (u & 1) else (byte & 15)
                v = (nib << 12) & 0xFFFF
                if v & 0x8000: v -= 0x10000
                v = (v >> sh) + ((o1 * k0 + o2 * k1 + 32) >> 6)
                v = max(-32768, min(32767, v))
                ch[c].append(v); o2, o1 = o1, v
            hist[c] = [o1, o2]
    if not stereo: return np.array(ch[0], dtype='<i2')
    n = min(len(ch[0]), len(ch[1])); a = np.empty(2 * n, '<i2'); a[0::2] = ch[0][:n]; a[1::2] = ch[1][:n]
    return a


if __name__ == '__main__':
    rate = int(sys.argv[1]) if len(sys.argv) > 1 else 18900
    d = open(os.path.join(ROOT, 'work', 'disc0', 'AUDIO', 'ENG_XA.RES'), 'rb').read()
    C = clips(d); want = [int(a) for a in sys.argv[2:]] or range(len(C))
    od = os.path.join(ROOT, 'work', 'voice', 'xa'); os.makedirs(od, exist_ok=True)
    for i in want:
        o, s = C[i]; pcm = decode(d[0x2000 + o:0x2000 + o + s])
        w = wave.open(os.path.join(od, '%03d.wav' % i), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(pcm.tobytes()); w.close()
        print(i, s, '%.2fs' % (len(pcm) / rate))
