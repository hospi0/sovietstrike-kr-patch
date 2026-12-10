# -*- coding: utf-8 -*-
r"""wld_scan.tsv 중 wld_asr.tsv 에 없는 것만 받아쓰기(조각마다) → work/voice/wld_asr2.tsv (2026-12-09)"""
import sys, struct, os, numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools')); import xa_dump
sys.stdout.reconfigure(encoding='utf-8')
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
old = {l.split('\t')[0] for l in open(os.path.join(ROOT, 'work', 'voice', 'wld_asr.tsv'), encoding='utf-8').read().splitlines()[1:]}
out = open(os.path.join(ROOT, 'work', 'voice', 'wld_asr2.tsv'), 'w', encoding='utf-8', newline='\n'); out.write('id\tfid\tpiece\trate\tsec\ten\n')
cache = {}
for l in open(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'), encoding='utf-8').read().splitlines()[1:]:
    c = l.split('\t')
    if c[0] in old: continue
    nm, x = c[0].split('@'); x = int(x, 16)
    if nm not in cache: cache[nm] = open(os.path.join(ROOT, 'work', 'disc0', 'WORLDS', nm + '.WLD'), 'rb').read()
    d = cache[nm]; n = int(c[2]); hl = 8 + 6 * n; tot = int(c[4])
    rates = [int(r) for r in c[3].split(',')]; st = [int(s) for s in c[5].split(',')] + [tot]
    for k in range(n):
        pcm = xa_dump.decode(d[x + hl + st[k]:x + hl + st[k + 1]]).astype(np.float32) / 32768; sr = rates[k] * 126
        xx = np.interp(np.arange(0, len(pcm), sr / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
        segs, _ = m.transcribe(xx, language='en', vad_filter=False, beam_size=5, condition_on_previous_text=False)
        t = ' '.join(s.text.strip() for s in segs)
        out.write('%s\t%s\t%d\t%d\t%.2f\t%s\n' % (c[0], c[1], k, sr, len(pcm) / sr, t)); out.flush()
        print(c[0], k, sr, '%.2f' % (len(pcm) / sr), t, flush=True)
