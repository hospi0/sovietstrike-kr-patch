# -*- coding: utf-8 -*-
r"""맵 음성 조각(AUDIO/*.AF?) 들으며 확인하는 페이지 (2026-12-09, 천외마경4 tools/voice_listen.py 를 옮김)
  work/voice/af_lang.tsv + work/voice/af/*.wav → opus(24 kbps) → work/check/맵음성_확인.html
  줄마다: 위스퍼 받아쓰기 · «들은 말» 입력 · «자막 필요 없음» 체크 → «결과 복사» = «장\t음성\t들은 말|(필요 없음)» 줄들
  python tools/voice_listen.py"""
import base64, html, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
FF = r'C:\claude\utils\ffmpeg-9.0.1-essentials_build\bin\ffmpeg.exe'

CSS = """:root{--bg:#f6f5f2;--fg:#1d1d1b;--mut:#6b6a66;--card:#fff;--line:#dedbd4;--acc:#b4441c}
@media (prefers-color-scheme:dark){:root{--bg:#1b1a19;--fg:#ece9e3;--mut:#a29e96;--card:#262523;--line:#3a3835;--acc:#e0774f}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,"Malgun Gothic",sans-serif}
main{max-width:980px;margin:0 auto;padding:16px}h1{font-size:20px;margin:8px 0}h2{font-size:17px;margin:24px 0 4px}p.note{color:var(--mut);margin:4px 0 16px}
.bar{position:sticky;top:0;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:2}
button{font:inherit;padding:6px 12px;border:1px solid var(--acc);background:var(--acc);color:#fff;border-radius:6px;cursor:pointer}
.row{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:10px 0}
.row.done{opacity:.55}
.hd{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.id{font-weight:600;font-family:ui-monospace,Consolas,monospace}
.meta{color:var(--mut);font-size:13px}audio{height:32px;max-width:100%}
.g{display:grid;grid-template-columns:84px 1fr;gap:4px 8px;margin-top:6px;font-size:14px}.g>span{color:var(--mut)}
input.t{font:inherit;width:100%;box-sizing:border-box;padding:5px 8px;border:1px solid var(--line);border-radius:5px;background:var(--bg);color:var(--fg)}
label{font-size:13px;color:var(--mut)}textarea{width:100%;height:160px;box-sizing:border-box;font:12px ui-monospace,Consolas,monospace;background:var(--card);color:var(--fg);border:1px solid var(--line);margin-top:12px}"""

JS = r"""function copyOut(){const L=[];document.querySelectorAll('.row').forEach(r=>{const t=r.querySelector('input.t').value.trim(),s=r.querySelector('input.s').checked;if(t||s)L.push(r.dataset.id+'\t'+(s?'(필요 없음)':t))});
const txt=L.join('\n');document.getElementById('out').value=txt;
navigator.clipboard.writeText(txt).then(()=>{document.getElementById('msg').textContent=L.length+'줄 복사됨'},()=>{document.getElementById('msg').textContent='아래 칸에서 복사해 주세요'})}
document.addEventListener('input',e=>{const r=e.target.closest('.row');if(r){const t=r.querySelector('input.t').value.trim(),s=r.querySelector('input.s').checked;r.classList.toggle('done',!!(t||s))}});"""


def opus(wav):
    fd, out = tempfile.mkstemp(suffix='.ogg'); os.close(fd)
    subprocess.run([FF, '-y', '-loglevel', 'error', '-i', wav, '-ac', '1', '-c:a', 'libopus', '-b:a', '24k', out], check=True)
    b = open(out, 'rb').read(); os.remove(out); return b


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    body = []; n = 0
    for l in open(os.path.join(ROOT, 'work', 'voice', 'af_lang.tsv'), encoding='utf-8').read().splitlines()[1:]:
        p = l.split(chr(9))
        if len(p) < 4: continue
        v, lang, prob, asr = p
        w = os.path.join(ROOT, 'work', 'voice', 'af', v + '.wav')
        import wave; ww = wave.open(w); dur = ww.getnframes() / ww.getframerate()
        b64 = base64.b64encode(opus(w)).decode(); n += 1
        body.append('<div class="row" data-id="%s"><div class="hd"><span class="id">%s</span><span class="meta">%.2f초</span>'
                    '<audio controls preload="none" src="data:audio/ogg;base64,%s"></audio></div>'
                    '<div class="g"><span>기계 받아쓰기</span><div class="meta">%s (%s %s)</div>'
                    '<span>들은 말</span><input class="t" placeholder="말이면 영어 그대로 적기 — 받아쓰기가 맞으면 «맞음»">'
                    '<span></span><label><input class="s" type="checkbox"> 자막 필요 없음(효과음·외침·비명)</label></div></div>'
                    % (v, v, dur, b64, html.escape(asr or '(없음)'), lang, prob))
    page = ('<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>맵 음성 조각 확인</title><style>' + CSS + '</style></head><body><main><h1>소비에트 스트라이크 맵 음성 조각(AF) 확인</h1>'
            '<p class="note">맵마다 있는 짧은 소리 %d개입니다. 기계 받아쓰기는 전부 헛것(«시청 감사» 류)이라 효과음일 가능성이 높지만 확인한 건 아닙니다. '
            '들어 보고 말이면 «들은 말»에 적고, 아니면 체크하세요. 다 하면 «결과 복사» → 대화창에 붙여 주세요. 몇 개만 들어 보고 «전부 효과음»이라고 알려 주셔도 됩니다.</p>'
            '<div class="bar"><button onclick="copyOut()">결과 복사</button><span id="msg" class="meta"></span></div>' % n + ''.join(body) +
            '<textarea id="out" placeholder="결과 복사를 누르면 여기에도 나옵니다"></textarea></main><script>' + JS + '</script></body></html>')
    p = os.path.join(ROOT, 'work', 'check', '맵음성_확인.html'); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, 'w', encoding='utf-8').write(page)
    print('%d개 → %s (%d KB)' % (n, p, os.path.getsize(p) // 1024))


if __name__ == '__main__':
    main()
