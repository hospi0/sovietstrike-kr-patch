# -*- coding: utf-8 -*-
"""wav 하나 받아쓰기(VAD 끔, 스테레오는 섞음) — whisper-venv python tools/asr_one.py a.wav [...]"""
import sys, wave
import numpy as np
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
for p in sys.argv[1:]:
    w = wave.open(p); rate = w.getframerate(); nc = w.getnchannels()
    a = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768
    if nc > 1: a = a.reshape(-1, nc).mean(1)
    n = int(len(a) * 16000 / rate); a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    seg, _ = m.transcribe(a, language='en', beam_size=5, condition_on_previous_text=False, vad_filter=False)
    print('==', p, '%.1fs' % (n / 16000))
    for s in seg: print('%6.2f %6.2f %s' % (s.start, s.end, s.text.strip()))
