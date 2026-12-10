# -*- coding: utf-8 -*-
"""VIDEOS.RES / FE_MOVIE.RES 동영상 소리 → work/voice/<vid|fe>/NNN.wav
  TERF: 색인 +0x1000 (시작, 크기)×n BE, 자료 시작 = 머리 0x24 의 값(VIDEOS 0x1800, FE_MOVIE 0x1000? → 머리에서 읽음)
  동영상 = 덩이(태그 4 + 크기 4 BE) 연속: 'k3Wl' 영상, 'Xa10' 소리(머리 16 B 뒤 XA ADPCM 스테레오 18.9 kHz, +12 = 누적 표본 프레임)
  python tools/vid_dump.py [VIDEOS|FE_MOVIE]"""
import os, struct, sys, wave
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import disc, xa_dump
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WHICH = {'VIDEOS': ('/VIDEOS/VIDEOS.RES', 'vid'), 'FE_MOVIE': ('/FRONTEND/FE_MOVIE.RES', 'fe')}


def entries(name):
    p = disc.bin_path(0); f = open(p, 'rb'); F = {n: (l, s) for n, l, s in disc.files(p)}
    l, s = F[WHICH[name][0]]
    h = disc.sec(f, l, 2)
    secs = [struct.unpack_from('>II', h, 0x14 + 8 * k) for k in range(3)]     # (시작, 크기) 구획 3개
    io, isz = secs[1]; do = secs[2][0]
    h = disc.sec(f, l, (io + isz + 2047) // 2048)
    E = [struct.unpack_from('>II', h, io + 8 * k) for k in range(isz // 8)]
    return f, l, do, [e for e in E if e[1]]


def chunks(v):
    i = 0
    while i < len(v) - 8:
        t = v[i:i + 4]; n = struct.unpack_from('>I', v, i + 4)[0]
        if n < 8: break
        yield t, v[i:i + n]; i += n


if __name__ == '__main__':
    name = sys.argv[1] if len(sys.argv) > 1 else 'VIDEOS'
    f, l, do, E = entries(name)
    od = os.path.join(ROOT, 'work', 'voice', WHICH[name][1]); os.makedirs(od, exist_ok=True)
    rows = []
    for k, (o, s) in enumerate(E):
        a = do + o; v = disc.sec(f, l + a // 2048, (a % 2048 + s + 2047) // 2048)[a % 2048:a % 2048 + s]
        c = Counter(); A = b''
        for t, ch in chunks(v):
            c[t] += 1
            if t == b'Xa10': A += ch[16:]
        pcm = xa_dump.decode(A, True) if A else None
        if pcm is not None and len(pcm):
            w = wave.open(os.path.join(od, '%03d.wav' % k), 'wb'); w.setnchannels(2); w.setsampwidth(2); w.setframerate(18900)
            w.writeframes(pcm.tobytes()); w.close()
        sec = len(pcm) / 2 / 18900 if pcm is not None else 0
        rows.append('%03d\t%d\t%s\t%.2f' % (k, s, ' '.join('%s=%d' % (t.decode('latin1'), n) for t, n in c.items()), sec))
        print(rows[-1], flush=True)
    open(os.path.join(od, '..', WHICH[name][1] + '_list.tsv'), 'w', encoding='utf-8').write('\n'.join(rows) + '\n')
