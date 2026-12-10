# -*- coding: utf-8 -*-
r"""WLD 음성 중 번역 없는 조각 목록 (2026-12-10) — 새턴 열쇠(ID#조각) 기준, 새턴·PS1 받아쓰기 나란히
  → work/tr/wld_todo.tsv (key sec rate sat_en ps1_en)   PS1 = (맵, 파일 번호, 조각) 같은 녹음"""
import sys, struct, glob, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); P1 = r'C:\claude\project\sovietstrike-ps1-kr-patch'
NM = {'BLKSEA': 'BLACKSEA', 'DRACLA': 'DRACULA'}
def rows(p): return [l.split('\t') for l in open(p, encoding='utf-8').read().splitlines()]
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    ko = set()
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_wld_*.tsv')):
        for r in rows(p):
            if len(r) > 1 and r[1].strip(): ko.add(r[0][4:] if '#' in r[0] else r[0][4:] + '#0')
    sen = {}
    for r in rows(os.path.join(ROOT, 'work', 'voice', 'wld_asr.tsv'))[1:]: sen[r[0] + '#0'] = r[-1]
    for r in rows(os.path.join(ROOT, 'work', 'voice', 'wld_asr2.tsv'))[1:]: sen[r[0] + '#' + r[2]] = r[-1]
    pen = {}
    for p in glob.glob(P1 + r'\work\disc0\DATA\*.WLD'):
        d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]; x = d.find(b'FAPG')
        while x >= 0:
            pen[(nm, struct.unpack_from('<H', d, x + 12)[0])] = x; x = d.find(b'FAPG', x + 4)
    pasr = {r[0]: r for r in rows(P1 + r'\work\voice\wld_asr.tsv')[1:]}
    out = ['key\tsec\trate\tsat_en\tps1_en']
    for r in rows(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'))[1:]:
        m = r[0].split('@')[0]; fid = int(r[1], 16); n = int(r[2]); rates = r[3].split(','); st = [int(v) for v in r[5].split(',')] + [int(r[4])]
        for k in range(n):
            key = '%s#%d' % (r[0], k)
            if key in ko: continue
            x = pen.get((NM.get(m, m), fid)); pr = pasr.get('%s@%X_%d' % (NM.get(m, m), x, k)) if x is not None else None
            sec = (st[k + 1] - st[k]) / 128 * 224 / (int(rates[k]) * 126)
            out.append('%s\t%.2f\t%s\t%s\t%s' % (key, sec, int(rates[k]) * 126, sen.get(key, ''), pr[4] if pr and len(pr) > 4 else ('(PS1 없음)' if x is None else '')))
    open(os.path.join(ROOT, 'work', 'tr', 'wld_todo.tsv'), 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')
    print(len(out) - 1)
