import sys, struct, glob, os, numpy as np
sys.path.insert(0, r'C:\claude\project\sovietstrike-kr-patch\tools'); import xa_dump
from faster_whisper import WhisperModel
m = WhisperModel('large-v3', device='cuda', compute_type='float16')
out = open(r'C:\claude\project\sovietstrike-kr-patch\work\voice\wld_asr.tsv', 'w', encoding='utf-8'); out.write('id\tfid\trate\tsec\ten\n')
for p in sorted(glob.glob(r'C:\claude\project\sovietstrike-kr-patch\work\disc0\WORLDS\*.WLD')):
    d = open(p, 'rb').read(); i = d.find(b'\x68\x68'); nm = os.path.basename(p)[:-4]
    while i >= 0:
        x = i - 10
        if x >= 0 and x % 2 == 0:
            fid, hl, tot, n = struct.unpack_from('>HHHH', d, x)
            if 1 <= n <= 12 and hl == 8 + 6 * n and 0 < tot < 0x10000:
                E = [struct.unpack_from('>HHH', d, x + 8 + 6 * k) for k in range(n)]
                if all(e[1] == 0x6868 and 40 <= e[0] <= 120 for e in E) and E[0][2] == 0:
                    pcm = xa_dump.decode(d[x + hl:x + hl + tot]).astype(np.float32) / 32768; sr = E[0][0] * 126
                    xx = np.interp(np.arange(0, len(pcm), sr / 16000), np.arange(len(pcm)), pcm).astype(np.float32)
                    segs, _ = m.transcribe(xx, language='en', vad_filter=False, beam_size=5)
                    out.write('%s@%X\t%02X\t%d\t%.2f\t%s\n' % (nm, x, fid, sr, len(pcm) / sr, ' '.join(s.text.strip() for s in segs))); out.flush()
        i = d.find(b'\x68\x68', i + 2)
