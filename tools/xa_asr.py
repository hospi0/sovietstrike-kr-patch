# -*- coding: utf-8 -*-
"""ENG_XA 클립 받아쓰기(위스퍼 large-v3, VAD 끔) → work/voice/xa_asr.tsv (클립 시작 끝 문장)
  C:/claude/utils/whisper-venv/Scripts/python.exe tools/xa_asr.py"""
import os, glob, wave
import numpy as np
from faster_whisper import WhisperModel
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
out = open(os.path.join(ROOT, 'work', 'voice', 'xa_asr.tsv'), 'w', encoding='utf-8')
out.write('clip\tstart\tend\ten\n')
for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'voice', 'xa', '*.wav'))):
    w = wave.open(p); rate = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768
    n = int(len(a) * 16000 / rate); a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    seg, _ = m.transcribe(a, language='en', beam_size=5, condition_on_previous_text=False, vad_filter=False)
    c = os.path.basename(p)[:3]; k = 0
    for s in seg:
        out.write('%s\t%.2f\t%.2f\t%s\n' % (c, s.start, s.end, s.text.strip())); k += 1
    if not k: out.write('%s\t0\t%.2f\t\n' % (c, n / 16000))
    out.flush(); print(c, k, flush=True)
