# -*- coding: utf-8 -*-
"""AUDIO/*.AF? (맵별 소리 묶음) → work/voice/af/<이름>_<조각>.wav
  머리: u16 번호, u32 ?, u16 조각 수 n, 조각마다 6 B (u16 ?, u16 0x6868, u16 시작/?) → 자료 = 머리 뒤, XA 소리 묶음 모노
  (시작 단위 미확정: 바이트로 가정하고 다음 시작까지 자름, 2026-12-09)"""
import os, glob, struct, sys, wave
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xa_dump
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
od = os.path.join(ROOT, 'work', 'voice', 'af'); os.makedirs(od, exist_ok=True)
for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'disc0', 'AUDIO', '*.AF?'))):
    d = open(p, 'rb').read(); n = struct.unpack_from('>H', d, 6)[0]; hl = 8 + 6 * n
    E = [struct.unpack_from('>HHH', d, 8 + 6 * k) for k in range(n)]
    body = d[hl:]; st = [e[2] for e in E] + [len(body)]
    nm = os.path.basename(p).replace('.', '_')
    for k in range(n):
        seg = body[st[k]:st[k + 1]]
        pcm = xa_dump.decode(seg)
        w = wave.open(os.path.join(od, '%s_%d.wav' % (nm, k)), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(E[k][0] * 252)   # 머리 값×252 = 표본율(75→18900, 짐작)
        w.writeframes(pcm.tobytes()); w.close()
        print(nm, k, E[k], len(seg), len(seg) % 128, '%.2fs' % (len(pcm) / 18900))
