# -*- coding: utf-8 -*-
"""짧은 wav 들 언어 자동 감지 받아쓰기 — whisper-venv python tools/asr_lang.py <폴더> <출력tsv>"""
import os, sys, glob, wave
import numpy as np
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
out = open(sys.argv[2], 'w', encoding='utf-8'); out.write('id\tlang\tprob\ttext\n')
for p in sorted(glob.glob(os.path.join(sys.argv[1], '*.wav'))):
    w = wave.open(p); rate = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), '<i2').astype(np.float32) / 32768
    n = int(len(a) * 16000 / rate); a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    a = np.concatenate([np.zeros(8000, np.float32), a, np.zeros(16000, np.float32)])     # 앞뒤 무음(짧은 외침용)
    seg, info = m.transcribe(a, beam_size=5, condition_on_previous_text=False, vad_filter=False)
    t = ' / '.join(s.text.strip() for s in seg)
    out.write('%s\t%s\t%.2f\t%s\n' % (os.path.basename(p)[:-4], info.language, info.language_probability, t)); out.flush()
