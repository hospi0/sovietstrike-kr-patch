# -*- coding: utf-8 -*-
r"""게임 중 무전(WLD·AF) 번역 못 한 조각 들으며 확인하는 페이지 (2026-12-10)
  소리 = PS1 DATA/*.WLD·*.AF? 'FAPG' 조각(SPU ADPCM, 자료 시작 u16@+0x0E + 0x1C, 율 = u16×126) — 새턴과 같은 녹음
  대상: ① work/tr/wld_todo.tsv 중 아직 번역 없는 것(새턴 열쇠) ② 새턴에 없는 PS1 AF 조각·새턴 빈칸 AF ③ PS1 받아쓰기 «헛것»인데 12초 미만
  → work/check/무전추가_확인.html   python tools/wld_listen.py"""
import base64, html, os, sys, struct, glob, wave, tempfile
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); P1 = r'C:\claude\project\sovietstrike-ps1-kr-patch'
sys.path.insert(0, HERE); import voice_listen as VL
sys.path.insert(0, P1 + r'\tools'); import af_dump
NM = {'BLKSEA': 'BLACKSEA', 'DRACLA': 'DRACULA'}
def rows(p): return [l.split('\t') for l in open(p, encoding='utf-8').read().splitlines()]
def fapg(d, x):
    size, n = struct.unpack_from('<I', d, x + 4)[0], struct.unpack_from('<H', d, x + 10)[0]
    E = [struct.unpack_from('<HHH', d, x + 0x14 + 6 * k) for k in range(n)]
    hl = struct.unpack_from('<H', d, x + 14)[0] + 0x1C; body = d[x + hl:x + size]; st = [e[2] for e in E] + [len(body)]
    return [(body[st[k]:st[k + 1]], max(1, E[k][0]) * 126) for k in range(n)]
def ogg(pcm_bytes, sr):
    pcm = af_dump.spu(pcm_bytes)
    fd, w = tempfile.mkstemp(suffix='.wav'); os.close(fd)
    ww = wave.open(w, 'wb'); ww.setnchannels(1); ww.setsampwidth(2); ww.setframerate(sr); ww.writeframes(pcm.tobytes()); ww.close()
    b = VL.opus(w); os.remove(w); return b, len(pcm) / sr
if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    wl = {}
    for p in glob.glob(P1 + r'\work\disc0\DATA\*.WLD'):
        d = open(p, 'rb').read(); nm = os.path.basename(p)[:-4]; x = d.find(b'FAPG')
        while x >= 0:
            wl[(nm, struct.unpack_from('<H', d, x + 12)[0])] = (d, x); x = d.find(b'FAPG', x + 4)
    ko = set()
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_wld_*.tsv')):
        for r in rows(p):
            if len(r) > 1 and r[1].strip(): ko.add(r[0][4:] if '#' in r[0] else r[0][4:] + '#0')
    scan = {r[0]: r for r in rows(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'))[1:]}
    items = []   # (id, 묶음 제목, 새턴 받아쓰기, PS1 받아쓰기, 소리 바이트, 율)
    for r in rows(os.path.join(ROOT, 'work', 'tr', 'wld_todo.tsv'))[1:]:
        if r[0] in ko: continue
        sid, k = r[0].split('#'); m = sid.split('@')[0]; fid = int(scan[sid][1], 16)
        d, x = wl[(NM.get(m, m), fid)]; b, sr = fapg(d, x)[int(k)]
        items.append(('wld:' + r[0], NM.get(m, m), r[3], r[4], b, sr))
    kaf = {r[0][3:] for r in rows(os.path.join(ROOT, 'work', 'tr', 'ko_af.tsv')) if len(r) > 1 and r[1].strip()}
    extra = {r[0] for r in rows(P1 + r'\work\tr_voice\ko_af_ps1_extra.tsv') if len(r) > 1 and r[1].strip()} if os.path.exists(P1 + r'\work\tr_voice\ko_af_ps1_extra.tsv') else set()
    for r in rows(P1 + r'\work\voice\af_asr126.tsv')[1:]:
        m, rest = r[0].split('_', 1); sk = {v: s for s, v in NM.items()}.get(m, m) + '_' + rest
        if sk in kaf or r[0] in extra: continue
        nm, af, k = r[0].rsplit('_', 2)
        d = open(P1 + r'\work\disc0\DATA\%s.%s' % (nm, af), 'rb').read(); b, sr = fapg(d, 0)[int(k)]
        items.append(('af:' + r[0], nm + ' (AF)', '', r[3] if len(r) > 3 else '', b, sr))
    for r in rows(P1 + r'\work\tr_voice\wld_missing.tsv')[1:]:
        if r[5] == '헛것' and float(r[3]) < 12 and not r[7]:
            d, x = wl[(r[0], int(r[1], 16))]; b, sr = fapg(d, x)[int(r[2])]
            items.append(('ps1:%s:%s#%s' % (r[0], r[1], r[2]), r[0] + ' (PS1만)', '', r[6], b, sr))
    order = ['BLACKSEA', 'CRIMEA', 'DRACULA', 'KHYBER', 'KREMLIN']
    items.sort(key=lambda t: (order.index(t[1].split()[0]), t[0]))
    body = []; cur = None
    for i, (iid, grp, se, pe, b, sr) in enumerate(items):
        if grp != cur: body.append('<h2>%s</h2>' % html.escape(grp)); cur = grp
        o, dur = ogg(b, sr)
        asr = ('새턴: %s<br>PS1: %s' % (html.escape(se or '(없음)'), html.escape(pe or '(없음)'))) if se or iid.startswith('wld:') else html.escape(pe or '(없음)')
        body.append('<div class="row" data-id="%s"><div class="hd"><span class="id">%s</span><span class="meta">%.2f초</span>'
                    '<audio controls preload="none" src="data:audio/ogg;base64,%s"></audio></div>'
                    '<div class="g"><span>기계 받아쓰기</span><div class="meta">%s</div>'
                    '<span>들은 말</span><input class="t" placeholder="영어 그대로 — 받아쓰기가 맞으면 «맞음», 새턴/PS1 중 맞는 쪽이면 «새턴»·«PS1»">'
                    '<span></span><label><input class="s" type="checkbox"> 자막 필요 없음(비명·웃음·신음·효과음)</label></div></div>'
                    % (iid, iid, dur, base64.b64encode(o).decode(), asr))
    n = len(items)
    page = ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>게임 중 무전 추가 확인</title><style>' + VL.CSS + '</style></head><body><main><h1>소비에트 스트라이크 게임 중 무전 — 받아쓰기 확인</h1>'
            '<p class="note">번역을 못 한 조각 %d개입니다(새턴·PS1 같은 녹음, 소리는 PS1 것). 기계 받아쓰기 두 개가 서로 다르거나 말이 안 되는 것들입니다. '
            '들어 보고 들은 말을 영어로 적거나, 맞는 받아쓰기 쪽(«새턴»/«PS1»/«맞음»)을 적고, 말이 아니면 체크하세요. 모르면 비워 두셔도 됩니다. '
            '다 하면 «결과 복사» → 대화창에 붙여 주세요.</p>'
            '<div class="bar"><button onclick="copyOut()">결과 복사</button><span id="msg" class="meta"></span></div>' % n + ''.join(body) +
            '<textarea id="out" placeholder="결과 복사를 누르면 여기에도 나옵니다"></textarea></main><script>' + VL.JS + '</script></body></html>')
    p = os.path.join(ROOT, 'work', 'check', '무전추가_확인.html')
    open(p, 'w', encoding='utf-8').write(page)
    print('%d개 → %s (%d KB)' % (n, p, os.path.getsize(p) // 1024))
