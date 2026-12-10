# -*- coding: utf-8 -*-
"""동영상 음성 단어 단위 시각 다시 뽑기(2026-12-09) — 번역표(ko_vid_*) 의 거친 시각(0.5초 격자)을 실제 말 시작·끝으로 고치는 용도.
  받아쓰기 설정은 처음(asr_dir.py)과 같고 word_timestamps 만 켬 → 구간 = 첫 단어 시작 ~ 끝 단어 끝.
  출력 work/voice/vid_words.tsv (번호, 시작, 끝, 영어)
  C:/claude/utils/whisper-venv/Scripts/python.exe tools/vid_words.py"""
import os, sys, wave
import numpy as np
from faster_whisper import WhisperModel
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load16(p):
    w = wave.open(p); sr = w.getframerate(); ch = w.getnchannels()
    a = np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, ch).mean(1).astype(np.float32) / 32768
    idx = np.arange(0, len(a), sr / 16000.0)
    return np.interp(idx, np.arange(len(a)), a).astype(np.float32)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    m = WhisperModel('large-v3', device='cuda', compute_type='float16')
    out = []
    d = os.path.join(ROOT, 'work', 'voice', 'vid')
    for f in sorted(os.listdir(d)):
        if not f.endswith('.wav'): continue
        k = int(f[:3])
        seg, _ = m.transcribe(load16(os.path.join(d, f)), language='en', beam_size=5, condition_on_previous_text=False,
                              vad_filter=False, word_timestamps=True)
        for s in seg:
            ws = [x for x in (s.words or []) if x.word.strip()]
            a, b = (ws[0].start, ws[-1].end) if ws else (s.start, s.end)
            out.append('%03d\t%.2f\t%.2f\t%.2f\t%.2f\t%s' % (k, a, b, s.start, s.end, s.text.strip()))
        print(f, flush=True)
    open(os.path.join(ROOT, 'work', 'voice', 'vid_words.tsv'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')
