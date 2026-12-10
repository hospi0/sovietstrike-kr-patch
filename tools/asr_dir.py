# -*- coding: utf-8 -*-
"""work/voice/<폴더>/*.wav 받아쓰기(위스퍼 large-v3, VAD 끔, 스테레오 섞음) → work/voice/<폴더>_asr.tsv (id start end en)
  whisper-venv python tools/asr_dir.py vid af"""
import os, sys, glob, wave
import numpy as np
from faster_whisper import WhisperModel
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
for sub in sys.argv[1:]:
    out = open(os.path.join(ROOT, 'work', 'voice', sub + '_asr.tsv'), 'w', encoding='utf-8'); out.write('id\tstart\tend\ten\n')
    for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'voice', sub, '*.wav'))):
        w = wave.open(p); rate = w.getframerate(); nc = w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768
        if nc > 1: a = a.reshape(-1, nc).mean(1)
        n = int(len(a) * 16000 / rate); a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
        seg, _ = m.transcribe(a, language='en', beam_size=5, condition_on_previous_text=False, vad_filter=False)
        c = os.path.splitext(os.path.basename(p))[0]; k = 0
        for s in seg:
            out.write('%s\t%.2f\t%.2f\t%s\n' % (c, s.start, s.end, s.text.strip())); k += 1
        if not k: out.write('%s\t0\t%.2f\t\n' % (c, n / 16000))
        out.flush(); print(sub, c, k, flush=True)
