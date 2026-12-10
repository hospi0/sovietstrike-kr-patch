# -*- coding: utf-8 -*-
"""한글 팩 + STRKTEXT.IDF 만들기 (2026-12-09)
  설계 = docs/00_초기조사.md §9.
  · 실행 파일(디스크) 수정 = STRKTEXT 적재 함수 0x0600BC04 20바이트(EXE_PATCH) 뿐:
      load_file("StrkText.idf", 1=HighRAM) → R0 = 핸들(+0 문장 구역 시작) → JMP @(0,R0) = 팩 입구, LDS PR 지연 슬롯(꼬리 호출)
  · 팩(= SIDF 문장 구역 맨 앞, 문장들은 그 뒤로 밀림) 입구 = init:
      STRKTEXT 포인터(0x060678E4) 저장 → 재배치(1회) → 글리프 주소 → 실행 중 패치 4곳 복사 → 캐시 비우기 → RTS(원래 호출자로)
  · 훅: 블리터 0x0600A614 / 폭 재기 0x0600AA40 / 줄 변환 0x0600AA90 / 줄바꿈 0x0600B654 (RUN_PATCHES, 원본 바이트 검산)
  python tools/kopack.py → work/build/STRKTEXT.IDF, work/build/exe_patch.bin(정보), 검산 출력"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import sh2asm, sidf, kocodec

EXE_BASE = 0x06004000
STRK_PTR = 0x060678E4
LEADIDX0 = kocodec.LEAD0 - 0x20                 # 글리프 번호 영역에서 앞 바이트
KW = 12                                         # 한글 레코드 폭(px)
# Strike Files 자막(2번 스테이트 화면 기준, 글자 층 = VDP1 VRAM 0x25C10080 320×240 16비트 투명 바탕)
SUB_BMP = 0x25C10080
SUB_X0, SUB_Y0, SUB_LH, SUB_W, SUB_LINES = 0, 216, 14, 308, 1       # 2026-12-09 «플스처럼 아래»: 맨 아래 한 줄(가운데, 줄마다 x), 넘치면 시간 나눠 쪽
SUB_FONT = 0
NCLIP = 11                                      # Strike Files 클립 0~10(파일 1~4 장면)
CLR_X0, CLR_X1, CLR_Y0, CLR_Y1 = 0, 320, 215, 230   # 12-09 실기 «너무 밑»: B 버튼 줄 잉크 202~213(sf 스테이트), 자막 잉크 216~226
# 2026-12-09 실기: 사진 왼쪽 위 장면은 머리글(타자기 기록 *(0x060703A0)+8 = y 144)과 겹침 → 하스피 «플스처럼 아래»: 화면 맨 아래 한 줄, 가운데(줄마다 x 바이트)
SF_SCREEN = 0x060193DC         # Strike Files 화면 함수(*(0x06067D10)+4)

# 글꼴 머리 +8 u32(높이,0,+A,+B) → (획 색, 그림자 색, 위 행)   ※ 'H' 글리프로 확인(tools/fon.py)
FONT_TAB = [
    (0x0C000606, 0xF, 1, 0),    # G_FEFNT8 (12행) — 획 F, 그림자 1, 대문자 2행
    (0x10000210, 0xC, 1, 0),    # G_FEFNT9 (16행) — 획 C, 그림자 1, 대문자 2행
    (0x1000020E, 0xE, 0, 0),    # G_SMFD   (16행) — 획 E, 그림자 없음(안티에일리어스), 대문자 1행
    (0x1000020C, 0xC, 1, 1),    # G_ALPHUD (16행) — 획 C, 그림자 1, 대문자 3행
]
FONT_DEF = (0xF, 1, 0)


# 2026-12-09 동영상 자막(docs §16) — 영상 준비 때 그 영상 자막만 G_DBGFON.FON(안 쓰는 디버그 글꼴 자리)에서 vid_buf 로 읽고,
#   프레임 디코드(0x060095C4) 뒤 영상 버퍼 아래쪽에 찍는다. 시각 = k3Wl 프레임 번호 × VID_P.
VID_N = 176
VID_P = 0.0809                 # 프레임 주기(초) — 176개 전부 같음(docs §16)
VID_BUF = 1024                 # 영상 하나 자막 덩이 최대
VID_RD = 3072                  # 읽기 버퍼(0x0603EC2C 위치 옮기기는 섹터 2048 단위로 내림 → 앞 나머지까지 읽음)
VID_TAIL = 0.4                 # 줄 끝 늘림(초, 다음 줄은 겹침 방지가 자름)
VID_MAXL = 3                   # 한 쪽 최대 줄 수(넘치면 시간 비례로 쪽 나눔)
VID_MARGIN = 8                 # 줄 폭 = 영상 폭 − 2×여백
VID_FILE_NAME = 'G_DBGFON.FON'
# 2026-12-09 지도 화면(SMFD) .xa 무전 자막(docs §19): 글자 층 = VDP2 8비트 비트맵(s1: 0x25E60000, 행 320), 설명 글 상자 자리
XA_X0, XA_Y0, XA_LH, XA_W, XA_MAXL = 40, 124, 13, 240, 2   # 12-09 게임 중 무전과 같은 덩이 → 2줄씩 쪽 나눔
# 2026-12-09 게임 중 무전(소리만) 자막: 게임 주 루프 0x060208F4 의 리터럴 0x06020A64(0x0601F10C) → xg_tick, HUD 비트맵(대상 0x25E6.. 모드 8) 맨 아래 가운데
XG_YB, XG_LH, XG_CY0, XG_CY1 = 205, 12, 193, 217          # 12-10 3차: 비트맵 행 217 아래는 화면에 안 나옴(무전 중 스테이트 during_1210: 217~239 에 그려졌는데 안 보임) → 게임 메시지 줄(203~216, 보이는 자리) 포함 194~216 두 줄, 게임의 줄 지우기는 자막 중 건너뜀(mclr)
NSF = 11                       # Strike Files 클립 0~10 은 따로(sub_*)
XA_CX0, XA_CX1, XA_CY0, XA_CY1 = 32, 292, 119, 199          # 지우는 사각(바이트)
XA_U = 1024                    # 시각 단위 = XA 소비 바이트 1024(= 0.0948 s, 초당 10800 B)
XA_TAB = []                    # [(클립, 파일 안 위치, 크기)]
AF_ASM_DATA = ''
AF_FILES = {}
VID_TAB = []                   # [(파일 안 위치, 크기)] × VID_N  — build() 가 채움
VID_FILE = b''


def vid_dims():
    import json
    p = os.path.join(ROOT, 'work', 'voice', 'vid_dims.json')
    if os.path.exists(p): return {int(k): tuple(v) for k, v in json.load(open(p)).items()}
    import vid_dump, disc
    f, l, do, E = vid_dump.entries('VIDEOS'); d = {}
    for k, (o, sz) in enumerate(E):
        a = do + o; v = disc.sec(f, l + a // 2048, (a % 2048 + 40000) // 2048 + 1)[a % 2048:a % 2048 + 40000]
        for t, ch in vid_dump.chunks(v):
            if t == b'k3Wl': d[k] = struct.unpack_from('>HH', ch, 8); break
    json.dump(d, open(p, 'w'))
    return d


def vid_rows():
    import glob
    rows = {}
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_vid_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if not v.strip(): continue
            c, t = k[4:].split('@'); a, b = map(float, t.split('-'))
            rows.setdefault(int(c), []).append((a, b, v))
    for c in rows: rows[c].sort()
    # 2026-12-09 오프닝 실기: 번역표 시각은 0.5초 격자로 거침 → tools/vid_words.py 단어 시각(같은 구간끼리 짝)으로 교체
    p = os.path.join(ROOT, 'work', 'voice', 'vid_words.tsv')
    if os.path.exists(p):
        W = {}
        for l in open(p, encoding='utf-8').read().splitlines():
            k, wa, wb, sa, sb, _ = l.split('\t', 5); W.setdefault(int(k), []).append((float(sa), float(sb), float(wa), float(wb)))
        for c, rr in rows.items():
            pick = []
            for a, b, v in rr:
                ov = lambda t: min(b, t[3]) - max(a, t[2])          # 단어 구간과 겹친 길이
                best = max(W.get(c, []), key=ov, default=None)
                pick.append(best if best and ov(best) > 0 else None)
            new = []
            for (a, b, v), t in zip(rr, pick):
                if t is not None and pick.count(t) == 1: a, b = t[2], t[3]   # 한 구간에 두 줄 이상 붙으면 원래 시각
                new.append((a, b, v))
            rows[c] = sorted(new)
    return rows


def vid_pages(codec, v, a, b, width, maxl=None):
    """줄바꿈 → VID_MAXL 줄 쪽들(고르게) + 쪽마다 글자 수 비례 시간"""
    lines = wrap_px(codec, v, width); maxl = maxl or VID_MAXL
    npg = -(-len(lines) // maxl); per = -(-len(lines) // npg)
    pages = [lines[i:i + per] for i in range(0, len(lines), per)]
    tot = sum(len(''.join(pg)) for pg in pages); out = []; t = a
    for i, pg in enumerate(pages):
        t1 = b if i == len(pages) - 1 else t + (b - a) * len(''.join(pg)) / tot
        out.append((t, t1, pg)); t = t1
    return out


def vid_subs(codec):
    """→ (표 [(위치, 크기)]×VID_N, 파일 바이트). 영상 덩이 = u16 번호, (u16 시작 프레임, u16 끝 프레임, u16 문장 위치)…, u16 0xFFFF, 문장(u8 줄 수, 줄마다 NUL 끝)"""
    dims = vid_dims(); rows = vid_rows(); W = fe8_widths()
    cw = lambda c: KW if c in codec.k else (W[0x85 - 0x20] if c == '…' else W[ord(c) - 0x20])
    tab, f = [], bytearray()
    F = lambda sec: max(0, int(round(sec / VID_P)))
    for k in range(VID_N):
        rr = rows.get(k)
        if not rr: tab.append((0, 0)); continue
        width = dims[k][0] - 2 * VID_MARGIN
        ents = []
        for i, (a, b, v) in enumerate(rr):
            b += VID_TAIL                                     # 말 끝난 뒤 읽을 시간
            if i + 1 < len(rr) and rr[i + 1][0] - b < 1.0: b = rr[i + 1][0]
            for t0, t1, pg in vid_pages(codec, v, a, b, width):
                for ln in pg: assert sum(cw(c) for c in ln) <= dims[k][0] - 4, ('영상 자막 줄 폭 넘침', k, ln)
                ents.append((F(t0), max(F(t1), F(t0) + 1), pg))
        for i in range(len(ents) - 1):                      # 겹침 방지(앞 줄 끝 ≤ 다음 시작)
            if ents[i][1] > ents[i + 1][0]: ents[i] = (ents[i][0], max(ents[i][0] + 1, ents[i + 1][0]), ents[i][2])
        head = bytearray(struct.pack('>H', k)); texts = bytearray()
        tbase = 2 + 6 * len(ents) + 2
        for sf, ef, pg in ents:
            head += struct.pack('>HHH', sf, ef, tbase + len(texts))
            texts += bytes([len(pg)]) + b''.join(codec.encode(x) + b'\0' for x in pg)
        blob = bytes(head + struct.pack('>H', 0xFFFF) + texts)
        assert len(blob) <= VID_BUF, ('영상 자막 덩이 큼', k, len(blob))
        f += b'\0' * (-len(f) % 4)
        assert len(f) % 2048 + len(blob) <= VID_RD
        tab.append((len(f), len(blob))); f += blob
    return tab, bytes(f)



def xa_clips():
    """지도 화면 .xa 무전 클립 번호(work/voice/xa_names.tsv — SMFD *TEXT.IDF 이름 해시 대조)"""
    # 12-09: 게임 중 무전(대본 표 0x0606896C·무작위 0x060276E0 가 번호로 재생)도 → Strike Files 0~10 뺀 369 클립 전부
    return list(range(NSF, 369))


def xa_subs(codec, f):
    """f(동영상 자막 파일 바이트) 뒤에 .xa 무전 덩이를 붙임 → (표 [(클립, 위치, 크기)], 새 파일)
    덩이 = u16 0x8000|클립, (u16 시작, u16 끝, u16 문장 위치)…(단위 XA 1024 B), u16 0xFFFF, 문장(u8 줄 수 + NUL 줄들)"""
    rows = {}
    import glob
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_xa_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if not v.strip(): continue
            c, t = k[3:].split('@'); a, b = map(float, t.split('-'))
            rows.setdefault(int(c), []).append((a, b, v))
    U = lambda sec: max(0, int(round(sec * 10800 / XA_U)))
    f = bytearray(f); tab = []
    for k in xa_clips():
        rr = sorted(rows.get(k, []))
        if not rr: continue
        ents = []
        for i, (a, b, v) in enumerate(rr):
            b += VID_TAIL
            if i + 1 < len(rr) and rr[i + 1][0] - b < 1.0: b = rr[i + 1][0]
            for t0, t1, pg in vid_pages(codec, v, a, b, XA_W, XA_MAXL):
                ents.append((U(t0), max(U(t1), U(t0) + 1), pg))
        for i in range(len(ents) - 1):
            if ents[i][1] > ents[i + 1][0]: ents[i] = (ents[i][0], max(ents[i][0] + 1, ents[i + 1][0]), ents[i][2])
        head = bytearray(struct.pack('>H', 0x8000 | k)); texts = bytearray()
        tbase = 2 + 6 * len(ents) + 2
        for sf, ef, pg in ents:
            head += struct.pack('>HHH', sf, ef, tbase + len(texts))
            texts += bytes([len(pg)]) + b''.join(codec.encode(x) + b'\0' for x in pg)
        blob = bytes(head + struct.pack('>H', 0xFFFF) + texts)
        f += b'\0' * (-len(f) % 4)
        while len(f) % 2048 + len(blob) > VID_RD: f += b'\0' * 4
        tab.append((k, len(f), len(blob))); f += blob
    return tab, bytes(f)


AF_HOLD = 40                   # 12-09 AF(판별 짧은 무전) 소리 끝난 뒤 자막 유지 프레임


def af_frames(nbytes, val):
    """12-10: AF·WLD 조각 재생 길이(VBlank) = 바이트/128×224 표본 ÷ (머리 값×126 Hz) × 60"""
    return max(1, int(round(nbytes / 128 * 224 / (val * 126) * 60)))


AF_MINF, AF_TAILF = 90, 24     # 12-10 실기 «반짝하고 안 나옴»: PS1 과 같이 쪽마다 최소 1.5초·끝난 뒤 0.4초(VBlank)


def af_chunk(codec, v, units):
    """units = 재생 길이(VBlank). 쪽마다 최소 AF_MINF(모자라면 전체를 늘림), 마지막 쪽 끝 = 길이 + AF_TAILF (그 뒤 af_hold)"""
    npg = len(vid_pages(codec, v, 0, units, XA_W, XA_MAXL))
    units = max(units, AF_MINF * npg) + AF_TAILF
    ents = []
    for t0, t1, pg in vid_pages(codec, v, 0, units, XA_W, XA_MAXL):
        ents.append([int(round(t0)), max(int(round(t1)), int(round(t0)) + 1), pg])
    ents[0][0] = 0; ents[-1][1] = max(ents[-1][1], units)
    for i in range(len(ents) - 1): ents[i][1] = ents[i + 1][0] = max(ents[i][0] + 1, ents[i + 1][0])
    head = bytearray(struct.pack('>H', 0x8000)); texts = bytearray(); tbase = 2 + 6 * len(ents) + 2
    for sf, ef, pg in ents:
        head += struct.pack('>HHH', sf, ef, tbase + len(texts))
        texts += bytes([len(pg)]) + b''.join(codec.encode(x) + b'\0' for x in pg)
    blob = bytes(head + struct.pack('>H', 0xFFFF) + texts)
    return blob + b'\0' * (-len(blob) % 4)


AF_BUF = 512                   # VRAM 꼬리 덩이를 옮겨 둘 상주 버퍼
AF_MAGIC = b'KOSB'


def af_subs(codec):
    """AUDIO/*.AF? 조각 자막(work/tr/ko_af.tsv, 12-09).
    ① 파일 꼬리(마지막 섹터 남는 자리, 4 정렬) = 'KOSB', u32 조각 수, 조각마다 u32 (위치<<16 | 크기, 0 = 없음), 덩이들 → 파일과 함께 VRAM 에 실림
    ② 꼬리 자리가 모자란 파일만 팩 상주(af_tab = 파일 머리 u32(+2), 조각, 덩이 라벨 … −1)
    덩이 = xa 덩이 꼴(단위 AF 자료 1024 B, 마지막 끝 0xFFFF). → (asm 자료, {파일 이름: 새 바이트})"""
    import glob
    ko = {}
    for l in open(os.path.join(ROOT, 'work', 'tr', 'ko_af.tsv'), encoding='utf-8').read().splitlines():
        k, _, v = l.partition('\t')
        if v.strip(): ko[k[3:]] = v
    tab = []; blobs = []; files = {}; big = 0
    for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'disc0', 'AUDIO', '*.AF?'))):
        d = open(p, 'rb').read()
        fid, hl, tot, n = struct.unpack_from('>HHHH', d, 0)
        assert hl + tot == len(d)
        key = struct.unpack_from('>I', d, 2)[0]
        offs = [struct.unpack_from('>H', d, 8 + 6 * k + 4)[0] for k in range(n)] + [tot]
        nm = os.path.basename(p).replace('.', '_')
        ch = {}
        for k in range(n):
            v = ko.get('%s_%d' % (nm, k))
            if v: ch[k] = af_chunk(codec, v, af_frames(offs[k + 1] - offs[k], struct.unpack_from('>H', d, 8 + 6 * k)[0]))
        if not ch: continue
        big = max(big, max(len(b) for b in ch.values()))
        pad = b'\0' * (-len(d) % 4)
        tail = bytearray(AF_MAGIC + struct.pack('>I', n) + bytes(4 * n))
        for k, b in ch.items():
            struct.pack_into('>I', tail, 8 + 4 * k, (len(tail) << 16) | len(b)); tail += b
        new = d + pad + bytes(tail)
        if -(-len(new) // 2048) == -(-len(d) // 2048):
            assert len(new) <= 0x10000 - 16, ('AF 묶음 VRAM 자리(64 KB) 넘침', nm)
            files[os.path.basename(p)] = new
        else:
            for k, b in ch.items():
                lab = 'afc_%d' % len(blobs); blobs.append((lab, b)); tab.append((key, k, lab))
    assert big <= AF_BUF, big
    s = 'af_cur:\n  .long 0xFFFFFFFF\naf_t0:\n  .long 0\naf_key:\n  .long 0\naf_hold:\n  .long 0\naf_ent:\n  .long 0xFFFFFFFF\naf_tab:\n'
    s += ''.join('  .long 0x%08X\n  .long %d\n  .long %s\n' % t for t in tab) + '  .long 0xFFFFFFFF\n'
    for lab, blob in blobs:
        s += lab + ':\n' + ''.join('  .long 0x%08X\n' % struct.unpack_from('>I', blob, i)[0] for i in range(0, len(blob), 4))
    s += 'af_buf:\n' + '  .long 0\n' * (AF_BUF // 4)
    return s, files


WLD_ORDER = ('BLKSEA', 'CRIMEA', 'DRACLA', 'KHYBER', 'KREMLIN')


def wld_subs(codec, vfile):
    """WORLDS/*.WLD 안 음성(묶음 0, work/voice/wld_scan.tsv) 자막(work/tr/ko_wld_*.tsv, 12-09 docs §26).
    열쇠 = (머리 u32(+2) = 머리 길이<<16|자료 길이, 자료+16 의 u32(u16 둘)) — 377개 겹침 0.
    상주: wkb(작전마다 wkey 끝) · wkey {K1, K2} … −1(작전순, 12-10 8 B) · wblk {파일 안 위치, 크기} × 5 · wb_buf(가장 큰 작전 묶음).
    G_DBGFON 끝(섹터 맞춤)에 작전 묶음 = 색인 {K1, K2, 조각, 묶음 안 위치} … −1 + 덩이. → (asm 자료, 새 vfile)"""
    import glob
    ko = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_wld_*.tsv'))):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if v.strip():
                k = k[4:]
                ko[k if '#' in k else k + '#0'] = v.strip()
    rows = [l.split('\t') for l in open(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'), encoding='utf-8').read().splitlines()[1:]]
    per = {w: [] for w in WLD_ORDER}; cache = {}; used = set()
    for c in rows:
        nm, x = c[0].split('@'); x = int(x, 16)
        if nm not in cache: cache[nm] = open(os.path.join(ROOT, 'work', 'disc0', 'WORLDS', nm + '.WLD'), 'rb').read()
        d = cache[nm]; n = int(c[2]); hl = 8 + 6 * n; tot = int(c[4])
        k1 = struct.unpack_from('>I', d, x + 2)[0]; k2 = struct.unpack_from('>I', d, x + hl + 16)[0]
        st = [int(v) for v in c[5].split(',')] + [tot]
        for k in range(n):
            v = ko.get('%s#%d' % (c[0], k))
            if not v: continue
            used.add('%s#%d' % (c[0], k))
            per[nm].append((k1, k2, k, af_chunk(codec, v, af_frames(st[k + 1] - st[k], int(c[3].split(',')[k])))))
    left = set(ko) - used
    assert not left, ('번역 열쇠가 wld_scan 에 없음', sorted(left)[:5])
    keys = {}
    vfile = bytearray(vfile); blk = []; big = 0
    for wi, w in enumerate(WLD_ORDER):
        vfile += bytes(-len(vfile) % 2048)
        ents = per[w]; idx = bytearray(); body = bytearray(); base = 16 * len(ents) + 4
        for k1, k2, k, b in ents:
            assert keys.setdefault((k1, k2), wi) == wi
            idx += struct.pack('>IIII', k1, k2, k, base + len(body)); body += b
        b = bytes(idx + struct.pack('>i', -1) + body)
        blk.append((len(vfile), len(b))); vfile += b; big = max(big, len(b))
    s = 'wb_cur:\n  .long 0xFFFFFFFF\nwblk:\n' + ''.join('  .long %d\n  .long %d\n' % t for t in blk)
    # 12-10: wkey 칸 12 → 8 B (작전 번호 칸 없앰 — 작전순으로 놓고 wkb = 작전마다 wkey 안 끝 위치), STRKTEXT 고정 칸 32섹터 넘침 때문
    ks = sorted(keys.items(), key=lambda t: t[1]); ends = [8 * sum(1 for _, wi in ks if wi <= w) for w in range(len(WLD_ORDER))]
    s += 'wkb:\n' + ''.join('  .long %d\n' % e for e in ends)
    s += 'wkey:\n' + ''.join('  .long 0x%08X\n  .long 0x%08X\n' % k for k, _ in ks) + '  .long 0xFFFFFFFF\n'
    s += 'wb_buf:\n' + '  .long 0\n' * ((big + 3) // 4)
    global WLD_INFO
    WLD_INFO = dict(blk=blk, n=sum(len(v) for v in per.values()), keys=len(keys), big=big)
    return s, bytes(vfile)


WLD_INFO = {}


def xa_asm():
    d = dict(AF_HOLD=AF_HOLD, XG_BAND4=(XG_CY1 - XG_CY0) * 320 // 4, XG_YB=XG_YB, XG_LH=XG_LH, XG_CY0=XG_CY0, XG_ROWS=XG_CY1 - XG_CY0, XA_X0=XA_X0, XA_Y0=XA_Y0, XA_LH=XA_LH, XA_CX0=XA_CX0, XA_CY0=XA_CY0, XA_FY0=XA_Y0 - 3, XA_FROWS=XA_MAXL * XA_LH + 4, XA_ROWS=XA_CY1 - XA_CY0, XA_COLS=XA_CX1 - XA_CX0, XA_COLS4=(XA_CX1 - XA_CX0) // 4)
    t = XA_ASM
    for k, v in d.items(): t = t.replace('{%s}' % k, str(v))
    assert '{' not in t
    return t


def vid_data_asm():
    nm = VID_FILE_NAME.encode() + b'\0'; nm += b'\0' * (-len(nm) % 4)
    s = 'vid_cur:\n  .long 0xFFFFFFFF\nvid_sz:\n  .long 0\nvid_base:\n  .long 0\nvg:\n' + '  .long 0\n' * 10 + 'tsave:\n' + '  .long 0\n' * 6
    s += 'kv_name:\n' + ''.join('  .long 0x%08X\n' % struct.unpack_from('>I', nm, i)[0] for i in range(0, len(nm), 4))
    s += 'vid_tab:\n' + ''.join('  .long %d\n  .long %d\n' % t for t in (VID_TAB or [(0, 0)] * VID_N))
    s += 'xa_cur:\n  .long 0xFFFFFFFF\nxa_last:\n  .long 0xFFFFFFFF\nxa_lastm:\n  .long 0xFFFFFFFF\nxg_svf:\n  .long 0\nwp_r1:\n  .long 0\n  .long 0\n  .long 0\n  .long 0\nxg_sv:\n  .long 0\n  .long 0\n  .long 0\n  .long 0\n  .long 0\n  .long 0\nxa_tab:\n' + ''.join('  .long %d\n  .long %d\n' % (k, (o << 12) | z) for k, o, z in XA_TAB) + '  .long 0xFFFFFFFF\n'
    s += AF_ASM_DATA
    s += 'vid_buf:\n' + '  .long 0\n' * (VID_RD // 4)
    return s


XA_ASM = r'''
mclr1:
  ; 12-10 3차: 게임 메시지 줄 지우기(0x0601D980·0x0601DE20 = HUD 층 x24~272 행 203~216) — 자막 중(xa_last ≠ −1)이면 건너뜀
  mov.l #0x0601D980,r1
  bra mclr
  nop
mclr2:
  mov.l #0x0601DE20,r1
mclr:
  mov.l #xa_last,r0
  mov.l @r0,r0
  cmp/eq #-1,r0
  bf mclr_s
  jmp @r1
  nop
mclr_s:
  rts
  nop
af_play:
  ; 12-09 AF 조각 재생 0x0600CF70(R4 0=멈춤·그 밖=재생(12-10 바로잡음), R5 묶음, R6 AF 번호, R7 조각) 감싸기 — 실제로 걸렸으면(열쇠·재생 표시) af_tab 에서 덩이 찾음
  sts.l pr,@-r15
  mov.l r4,@-r15
  mov.l r5,@-r15
  mov.l r6,@-r15
  mov.l r7,@-r15
  mov.l #0x0600CF70,r0
  jsr @r0
  nop
  mov.l r0,@-r15
  mov.l @(16,r15),r0
  ; 12-10 실기 «추락하면… 새턴에 안 나옴»: 0x0600CF70 은 R4=0 이 멈춤(0x0600D128), R4≠0 이 재생 — 예전 «R4 0=재생»은 거꾸로였음
  tst r0,r0
  bt ap_ret
  mov.l @(12,r15),r4
  exts.w r4,r4
  mov.l @(8,r15),r5
  exts.w r5,r5
  mov.l @(4,r15),r6
  exts.w r6,r6
  mov r4,r1
  shll16 r1
  mov r5,r2
  shll8 r2
  or r2,r1
  or r6,r1
  mov.l #0x0607584C,r2
  mov.l @r2,r2
  mov.l @(32,r2),r0
  cmp/eq r1,r0
  bf ap_ret
  mov.l #af_key,r3
  mov.l r1,@r3
  add #29,r2
  mov.b @r2,r0
  cmp/eq #1,r0
  bf ap_ret
  mov.l #0x0600D1AC,r0
  jsr @r0
  nop
  tst r0,r0
  bt ap_ret
  mov r0,r2
  mov.w @(2,r2),r0
  mov r0,r1
  shll16 r1
  mov.w @(4,r2),r0
  extu.w r0,r0
  or r0,r1
  mov.l @(4,r15),r6
  exts.w r6,r6
  ; 파일 꼬리(VRAM): base + ((머리+자료 길이 + 3) & ~3) 에 'KOSB'
  mov r1,r3
  shlr16 r3
  extu.w r1,r4
  add r4,r3
  add #3,r3
  mov #-4,r0
  and r0,r3
  add r2,r3
  mov.l @r3,r0
  mov.l #0x4B4F5342,r4
  cmp/eq r4,r0
  bf ap_res
  mov.l @(4,r3),r0
  cmp/hs r0,r6
  bt ap_res
  mov r6,r0
  shll2 r0
  add #8,r0
  mov.l @(r0,r3),r4
  tst r4,r4
  bt ap_res
  mov r4,r7
  extu.w r7,r7
  shlr16 r4
  add r3,r4
  mov.l #af_buf,r5
ap_cp:
  mov.w @r4+,r0
  mov.w r0,@r5
  add #-2,r7
  cmp/pl r7
  bt/s ap_cp
  add #2,r5
  mov.l #af_buf,r0
  bra ap_set
  nop
ap_res:
  ; 12-10 실기 크래시(crash_1210: 0x0603E2EC 전송 끝 기다림에서 멈춤, 스택 = 소리 대본 0x0600E77A → af_play → wld_find → 읽기):
  ;   소리 대본 처리 중엔 CD 를 못 읽음 → 상주 af_tab 만 여기서 찾고, WLD 는 «찾아 줘» 표시(wp_*)만 남겨 xg_tick(주 루프)이 읽고 찾음
  mov.l #af_tab,r3
ap_find:
  mov.l @r3,r0
  cmp/eq #-1,r0
  bt ap_pend
  cmp/eq r1,r0
  bf ap_next
  mov.l @(4,r3),r0
  cmp/eq r6,r0
  bf ap_next
  mov.l @(8,r3),r0
ap_set:
  mov.l #af_cur,r1
  mov.l r0,@r1
  mov.l #0x060717C4,r1
  mov.l @r1,r1
  mov.l #af_t0,r3
  mov.l r1,@r3
  mov.l #af_hold,r1
  mov #0,r0
  mov.l r0,@r1
  mov.l #xa_last,r1
  mov #-2,r0
  bra ap_ret
  mov.l r0,@r1
ap_next:
  bra ap_find
  add #12,r3
ap_pend:
  mov.l #wp_r1,r3
  mov.l r1,@r3
  mov.l r2,@(4,r3)
  mov.l r6,@(8,r3)
  mov #1,r0
  mov.l r0,@(12,r3)
  mov.l #af_cur,r1
  mov #-1,r0
  mov.l r0,@r1
ap_ret:
  mov.l @r15+,r0
  add #16,r15
  lds.l @r15+,pr
  rts
  nop

wld_find:
  ; 12-09 WLD 안 음성(묶음 0) 자막: r1 = 머리 u32(+2), r2 = 파일 주소, r6 = 조각 → r0 = 덩이 주소 또는 0 (r1~r14 보존)
  ; wkey 에서 작전 번호 → 실린 작전 묶음(wb_cur)이 아니면 G_DBGFON 에서 그 작전 묶음을 wb_buf 로 한 번 읽음
  sts.l pr,@-r15
  mov.l r1,@-r15
  mov.l r2,@-r15
  mov.l r3,@-r15
  mov.l r4,@-r15
  mov.l r5,@-r15
  mov.l r6,@-r15
  mov.l r7,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov.l r14,@-r15
  mov r1,r8
  mov r6,r10
  mov r1,r3
  shlr16 r3
  add r2,r3
  add #16,r3
  mov.w @r3,r4
  shll16 r4
  mov.w @(2,r3),r0
  extu.w r0,r0
  or r0,r4
  mov r4,r9
  mov.l #wkey,r3
wf_k:
  mov.l @r3,r0
  cmp/eq #-1,r0
  bt wf_no
  cmp/eq r8,r0
  bf wf_kn
  mov.l @(4,r3),r0
  cmp/eq r9,r0
  bt wf_kh
wf_kn:
  bra wf_k
  add #8,r3
wf_kh:
  ; 작전 번호 = wkb 끝 위치 중 (r3 − wkey) 이상인 것 개수 (12-10)
  mov.l #wkey,r0
  mov r3,r11
  sub r0,r11
  mov.l #wkb,r1
  mov #0,r7
wf_m:
  mov.l @r1+,r0
  cmp/hs r0,r11
  bf wf_md
  bra wf_m
  add #1,r7
wf_md:
  mov r7,r11
  mov.l #wb_cur,r3
  mov.l @r3,r0
  cmp/eq r11,r0
  bt wf_have
  mov #-1,r0
  mov.l r0,@r3
  mov.l #wblk,r3
  mov r11,r0
  shll2 r0
  shll r0
  add r0,r3
  mov.l @r3,r12
  mov.l @(4,r3),r13
  mov.l #kv_name,r4
  mov.l #0x0606AC1C,r1
  mov.l @r1,r5
  mov.l #0x0603EAC8,r0
  jsr @r0
  nop
  mov r0,r14
  mov #4,r1
  cmp/hi r1,r14
  bt wf_no
  mov r14,r4
  mov r12,r5
  mov #0,r6
  mov.l #0x0603EC2C,r0
  jsr @r0
  nop
  mov r14,r4
  mov.l #wb_buf,r5
  mov r13,r6
  mov #0,r7
  mov.l #0x0603EDE4,r0
  jsr @r0
  nop
  mov r14,r4
  mov.l #0x0603E5B0,r0
  jsr @r0
  nop
  mov.l #wb_cur,r3
  mov.l r11,@r3
wf_have:
  mov.l #wb_buf,r3
wf_b:
  mov.l @r3,r0
  cmp/eq #-1,r0
  bt wf_no
  cmp/eq r8,r0
  bf wf_bn
  mov.l @(4,r3),r0
  cmp/eq r9,r0
  bf wf_bn
  mov.l @(8,r3),r0
  cmp/eq r10,r0
  bt wf_bh
wf_bn:
  bra wf_b
  add #16,r3
wf_bh:
  mov.l @(12,r3),r0
  mov.l #wb_buf,r1
  bra wf_ret
  add r1,r0
wf_no:
  mov #0,r0
wf_ret:
  mov.l @r15+,r14
  mov.l @r15+,r13
  mov.l @r15+,r12
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  mov.l @r15+,r7
  mov.l @r15+,r6
  mov.l @r15+,r5
  mov.l @r15+,r4
  mov.l @r15+,r3
  mov.l @r15+,r2
  mov.l @r15+,r1
  lds.l @r15+,pr
  rts
  nop
  .pool

xa_open:
  sts.l pr,@-r15
  mov.l r4,@-r15
  mov.l r5,@-r15
  mov.l r6,@-r15
  mov.l r7,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l #xa_cur,r1
  mov #-1,r0
  mov.l r0,@r1
  mov.l #xa_last,r1
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt xo_nl
  mov #-2,r0
  mov.l r0,@r1
xo_nl:
  mov.l #xa_lastm,r1
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt xo_nl2
  mov #-2,r0
  mov.l r0,@r1
xo_nl2:
  mov r13,r10
  mov.l #xa_tab,r1
xo_find:
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt xo_done
  cmp/eq r10,r0
  bt xo_hit
  bra xo_find
  add #8,r1
xo_hit:
  ; 12-10 3차(크기): xa_tab 칸 = (클립, 위치<<12 | 크기) 8 B
  mov.l @(4,r1),r0
  mov r0,r9
  shlr8 r9
  shlr2 r9
  shlr2 r9
  mov.l #4095,r2
  and r2,r0
  mov r9,r1
  mov.l #2047,r2
  and r2,r1
  add r1,r0
  sub r1,r9
  mov.l #vid_buf,r2
  add r1,r2
  mov.l #vid_base,r3
  mov.l r2,@r3
  mov.l #vid_sz,r1
  mov.l r0,@r1
  mov.l #vid_cur,r1
  mov #-1,r0
  mov.l r0,@r1
  mov.l #kv_name,r4
  mov.l #0x0606AC1C,r1
  mov.l @r1,r5
  mov.l #0x0603EAC8,r0
  jsr @r0
  nop
  mov r0,r8
  mov #4,r1
  cmp/hi r1,r8
  bt xo_done
  mov r8,r4
  mov r9,r5
  mov #0,r6
  mov.l #0x0603EC2C,r0
  jsr @r0
  nop
  mov r8,r4
  mov.l #vid_buf,r5
  mov.l #vid_sz,r1
  mov.l @r1,r6
  mov #0,r7
  mov.l #0x0603EDE4,r0
  jsr @r0
  nop
  mov r8,r4
  mov.l #0x0603E5B0,r0
  jsr @r0
  nop
  mov.l #xa_cur,r1
  mov.l r10,@r1
xo_done:
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  mov.l @r15+,r7
  mov.l @r15+,r6
  mov.l @r15+,r5
  mov.l @r15+,r4
  lds.l @r15+,pr
  mov.l #0x06006730,r0
  jmp @r0
  nop

  .pool
xa_frame:
  sts.l pr,@-r15
  mov.l #0x060121CC,r0
  jsr @r0
  nop
  mov.l r0,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov #-1,r2
  mov.l #0x06067BD4,r1
  mov.b @r1,r0
  tst r0,r0
  bt xf_have
  mov.l #0x0607583C,r1
  mov.l @r1,r0
  cmp/eq #2,r0
  bf xf_have
  mov.l #xa_cur,r1
  mov.l @r1,r3
  mov r3,r0
  cmp/eq #-1,r0
  bt xf_have
  mov.l #vid_base,r11
  mov.l @r11,r11
  mov.w @r11,r0
  extu.w r0,r0
  mov.l #0x8000,r1
  or r1,r3
  cmp/eq r3,r0
  bf xf_have
  mov.l #0x06075838,r1
  mov.l @r1,r10
  shlr8 r10
  shlr2 r10
  mov r11,r1
  add #2,r1
xf_find:
  mov.w @r1,r0
  cmp/eq #-1,r0
  bt xf_have
  extu.w r0,r3
  cmp/hs r3,r10
  bf xf_next
  mov.w @(2,r1),r0
  extu.w r0,r3
  cmp/hs r3,r10
  bt xf_next
  bra xf_have
  mov r1,r2
xf_next:
  bra xf_find
  add #6,r1
xf_have:
  ; 12-09 실기 «긴급 송신 첫 자막 안 나옴»: 지도 화면은 자기 «마지막 쪽»(xa_lastm) — 게임 중 xg_tick 과 같이 쓰면 첫 쪽을 그린 걸로 알고 건너뜀
  ; 12-09 실기 «여전히 첫 자막 안 나옴»: 쪽 바뀔 때 한 번만 그리면 무전 시작 직후 게임이 상자를 지워 첫 쪽이 사라짐 → 같은 쪽이면 지우지 말고 매 프레임 다시 찍음
  mov.l #xa_lastm,r1
  mov.l @r1,r3
  mov #0,r10
  cmp/eq r2,r3
  bf xf_chg
  mov r2,r0
  cmp/eq #-1,r0
  bt xf_ret
  mov #1,r10
xf_chg:
  mov.l #0x0607005C,r8
  mov.l @r8,r9
  mov.l #0xFFF00000,r0
  and r9,r0
  mov.l #0x25E00000,r3
  cmp/eq r3,r0
  bf xf_ret
  mov.w @(14,r8),r0
  cmp/eq #8,r0
  bf xf_ret
  mov.w @(10,r8),r0
  extu.w r0,r12
  mov.l r2,@r1
  tst r10,r10
  bf xf_chk
  mov.l #{XA_CY0},r0
  mulu.w r0,r12
  sts macl,r3
  add r9,r3
  add #{XA_CX0},r3
  mov #{XA_ROWS},r4
  mov #0,r0
xc_row:
  mov r3,r5
  mov.l #{XA_COLS},r6
xc_col:
  mov.b r0,@r5
  dt r6
  bf/s xc_col
  add #1,r5
  dt r4
  bf/s xc_row
  add r12,r3
  bra xf_draw
  nop
xf_chk:
  ; 12-09 실기 «자막 배경 지지직»: 매 프레임 찍으면 글자 칸이 잠깐 투명(0) → 같은 쪽이면 받침 띠에 0 이 있을 때(게임이 지움)만 다시 찍음
  mov.l #{XA_FY0},r0
  mulu.w r0,r12
  sts macl,r3
  add r9,r3
  add #{XA_CX0},r3
  mov #{XA_FROWS},r4
  mov.l #0x01010101,r6
  mov.l #0x80808080,r7
xk_row:
  mov r3,r5
  mov #{XA_COLS4},r1
xk_col:
  mov.l @r5+,r0
  mov r0,r13
  sub r6,r13
  not r0,r0
  and r0,r13
  tst r7,r13
  bf xf_draw
  dt r1
  bf xk_col
  dt r4
  bf/s xk_row
  add r12,r3
  bra xf_ret
  nop
xf_draw:
  mov r2,r0
  cmp/eq #-1,r0
  bt xf_ret
  mov.w @(4,r2),r0
  extu.w r0,r9
  add r11,r9
  mov.b @r9+,r10
  extu.b r10,r10
  mov.l #{XA_Y0},r13
xf_line:
  tst r10,r10
  bt xf_fill
  add #-4,r15
  mov.l r9,@r15
  mov #0,r4
  mov #{XA_X0},r5
  mov r13,r6
  mov #0,r7
  mov.l #0x0600AC24,r0
  jsr @r0
  nop
  add #4,r15
xf_skip:
  mov.b @r9+,r0
  tst r0,r0
  bf xf_skip
  add #{XA_LH},r13
  bra xf_line
  add #-1,r10
xf_fill:
  ; 12-09 실기 «흐려»: 이 층(NBG1)은 반투명(색 계산) → 자막 상자 안 투명(0)을 검정(1)으로 받침
  mov.l #0x0607005C,r8
  mov.l @r8,r3
  mov.l #{XA_FY0},r0
  mulu.w r0,r12
  sts macl,r0
  add r0,r3
  add #{XA_CX0},r3
  mov #{XA_FROWS},r4
xff_row:
  mov r3,r5
  mov.l #{XA_COLS},r6
xff_col:
  mov.b @r5,r0
  tst r0,r0
  bf xff_n
  mov #1,r0
  mov.b r0,@r5
xff_n:
  dt r6
  bf/s xff_col
  add #1,r5
  dt r4
  bf/s xff_row
  add r12,r3
xf_ret:
  mov.l @r15+,r13
  mov.l @r15+,r12
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  mov.l @r15+,r0
  lds.l @r15+,pr
  rts
  nop

  .pool

xg_tick:
  ; 12-10 실기 «자막 심하게 깜빡임»: 주 루프는 0x060208F4(0x0601F10C) 다음 0x060208FA 에서 HUD 다시 그리기(0x0601D46C, 층 전체 지움 포함 — af_none 에서 HUD 비트맵 전부 0)
  ;   → xg_tick 을 HUD 호출 자리(리터럴 0x06020A68)로 옮겨 HUD 를 먼저 부르고 그 위에 자막
  ; 2026-12-09 게임 중 무전 자막 — 원 함수 뒤, XA 재생 중(상태 2)이고 덩이 머리 = 0x8000|클립이면 위치로 줄 찾기
  ;   바뀌면 아래 띠 지우고 찍기, 안 바뀌어도 매 프레임 다시 찍기(HUD 가 층을 지워도 남게)
  sts.l pr,@-r15
  mov.l #0x0601D46C,r0
  jsr @r0
  nop
  mov.l r0,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov.l r14,@-r15
  ; 12-10: af_play 가 남긴 WLD «찾아 줘»(wp_on) → 여기(주 루프)서 wld_find(작전 묶음 첫 읽기 포함) → af_cur
  mov.l #wp_r1,r3
  mov.l @(12,r3),r0
  tst r0,r0
  bt xg_nopend
  mov #0,r0
  mov.l r0,@(12,r3)
  mov.l @r3,r1
  mov.l @(4,r3),r2
  mov.l @(8,r3),r6
  mov.l #wld_find,r0
  jsr @r0
  nop
  tst r0,r0
  bt xg_nopend
  mov.l #af_cur,r1
  mov.l r0,@r1
  mov.l #0x060717C4,r1
  mov.l @r1,r1
  mov.l #af_t0,r3
  mov.l r1,@r3
  mov.l #af_hold,r1
  mov #0,r0
  mov.l r0,@r1
  mov.l #xa_last,r1
  mov #-2,r0
  mov.l r0,@r1
xg_nopend:
  mov #-1,r2
  ; 12-09 AF(판별 메모리 소리, 짧은 상황 무전): 재생 중 목소리 구조체 *(0x0607584C) 열쇠(+0x20)·재생 표시(+0x1D)·현재−시작(+8−+4) 로 줄 찾기
  mov.l #af_cur,r1
  mov.l @r1,r11
  mov r11,r0
  cmp/eq #-1,r0
  bt xg_xa
  ; 12-10 실기 «잠깐 반짝하고 안 나옴»: 목소리 +8 은 소리 메모리로 옮긴 위치라 시작 직후 끝(+12)에 닿음 → 시간 = 자막 켠 뒤 VBlank 수(0x060717C4),
  ;   쪽 시각도 VBlank(재생 길이 = 바이트/128×224/(값×126)×60). 끝은 마지막 쪽 끝 + af_hold.
  mov.l #0x060717C4,r1
  mov.l @r1,r10
  mov.l #af_t0,r1
  mov.l @r1,r0
  sub r0,r10
  mov r11,r1
  add #2,r1
af_find:
  mov.w @r1,r0
  cmp/eq #-1,r0
  bt xg_afh
  extu.w r0,r3
  cmp/hs r3,r10
  bf af_next
  mov.w @(2,r1),r0
  extu.w r0,r3
  cmp/hs r3,r10
  bt af_next
  mov r1,r2
  mov.l #af_ent,r1
  mov.l r2,@r1
  mov.l #af_hold,r1
  mov.l #{AF_HOLD},r0
  bra xg_have
  mov.l r0,@r1
af_next:
  bra af_find
  add #6,r1
xg_afh:
  mov.l #af_hold,r1
  mov.l @r1,r0
  cmp/pl r0
  bf xg_afoff
  add #-1,r0
  mov.l r0,@r1
  mov.l #af_ent,r1
  bra xg_have
  mov.l @r1,r2
xg_afoff:
  mov.l #af_cur,r1
  mov #-1,r0
  mov.l r0,@r1
xg_xa:
  mov.l #0x0607583C,r1
  mov.l @r1,r0
  cmp/eq #2,r0
  bf xg_have
  mov.l #xa_cur,r1
  mov.l @r1,r3
  mov r3,r0
  cmp/eq #-1,r0
  bt xg_have
  mov.l #vid_base,r11
  mov.l @r11,r11
  mov.w @r11,r0
  extu.w r0,r0
  mov.l #0x8000,r1
  or r1,r3
  cmp/eq r3,r0
  bf xg_have
  mov.l #0x06075838,r1
  mov.l @r1,r10
  shlr8 r10
  shlr2 r10
  mov r11,r1
  add #2,r1
xg_find:
  mov.w @r1,r0
  cmp/eq #-1,r0
  bt xg_have
  extu.w r0,r3
  cmp/hs r3,r10
  bf xg_next
  mov.w @(2,r1),r0
  extu.w r0,r3
  cmp/hs r3,r10
  bt xg_next
  bra xg_have
  mov r1,r2
xg_next:
  bra xg_find
  add #6,r1
xg_have:
  ; 게임 화면에서 자막 중이면 지도 «마지막 쪽»을 무효(-2) → 지도 들어가자마자 다시 그림, 자막 없으면 -1(설명문 지우지 않게)
  mov.l #xa_lastm,r1
  mov r2,r0
  cmp/eq #-1,r0
  bt xg_lm
  mov #-2,r0
xg_lm:
  mov.l r0,@r1
  ; 12-10 실기 «새턴 짧은 무전 자막 안 나옴»: 게임 중 그리기 대상은 대개 초기화(0x06013DB8)의 모드 4(VDP1 0x25C10080) —
  ;   HUD(모드 1)로는 깜빡이 글(0x0601D47A)이 있을 때만 바뀜 → 그릴·지울 게 있으면 대상을 HUD 로(0x0600B200(1)) 바꾸고 xg_ret 에서 원래 20 B·모드 바이트 되돌림
  mov r2,r0
  cmp/eq #-1,r0
  bf xg_force
  mov.l #xa_last,r1
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt xg_rj
xg_force:
  ; (12-10 크기) 0x0600B200(1) 이 바꾸는 칸 = +0 주소·+8 모드 바이트(=*(0x0600B2BC))·+14 모드 → +0·+8·+12 워드만 저장
  mov.l #xg_sv,r3
  mov.l #0x0607005C,r1
  mov.l @r1,r0
  mov.l r0,@r3
  mov.l @(8,r1),r0
  mov.l r0,@(8,r3)
  mov.l @(12,r1),r0
  mov.l r0,@(12,r3)
  mov.l r2,@-r15
  mov #1,r4
  mov #0,r5
  mov.l #0x0600B200,r0
  jsr @r0
  nop
  mov.l @r15+,r2
  mov.l #xg_svf,r1
  mov #1,r0
  mov.l r0,@r1
  mov.l #0x0607005C,r8
  mov.l @r8,r9
  mov.l #0xFFF00000,r0
  and r9,r0
  mov.l #0x25E00000,r3
  cmp/eq r3,r0
  bf xg_rj
  mov.w @(14,r8),r0
  cmp/eq #8,r0
  bf xg_rj
  mov.w @(10,r8),r0
  extu.w r0,r12
  mov.l #xa_last,r1
  mov.l @r1,r3
  cmp/eq r2,r3
  bf xg_new
  bra xg_same
  nop
xg_new:
  mov.l r2,@r1
  mov.l #{XG_CY0},r0
  mulu.w r0,r12
  sts macl,r3
  add r9,r3
  mov #{XG_ROWS},r4
  mov #0,r0
xgc_row:
  mov r3,r5
  mov r12,r6
xgc_col:
  mov.b r0,@r5
  dt r6
  bf/s xgc_col
  add #1,r5
  dt r4
  bf/s xgc_row
  add r12,r3
  bra xg_draw
  nop
xg_rj:
  bra xg_ret
  nop
xg_same:
  ; 12-10 3차: 자막 중엔 게임의 메시지 줄 지우기를 mclr 가 건너뛰므로 같은 쪽이면 다시 안 그림
  bra xg_ret
  nop
xg_draw:
  mov r2,r0
  cmp/eq #-1,r0
  bt xg_ret
  mov.w @(4,r2),r0
  extu.w r0,r9
  add r11,r9
  mov.b @r9+,r10
  extu.b r10,r10
  mov r10,r0
  add #-1,r0
  mov #{XG_LH},r1
  mulu.w r1,r0
  sts macl,r0
  mov.l #{XG_YB},r13
  sub r0,r13
xg_line:
  tst r10,r10
  bt xg_fill
  mov #0,r4
  mov r9,r5
  mov.l #0x0600AA40,r0
  jsr @r0
  nop
  mov r12,r5
  sub r0,r5
  cmp/pz r5
  bt xg_xok
  mov #0,r5
xg_xok:
  shlr r5
  add #-4,r15
  mov.l r9,@r15
  mov #0,r4
  mov r13,r6
  mov #0,r7
  mov.l #0x0600AC24,r0
  jsr @r0
  nop
  add #4,r15
xg_skip:
  mov.b @r9+,r0
  tst r0,r0
  bf xg_skip
  add #{XG_LH},r13
  bra xg_line
  add #-1,r10
xg_fill:
  ; 12-10 4차(하스피 «흰색에 검은 그림자»): HUD 층 팔레트 = CRAM 뱅크 1(256~, 모드 2 4 B, 초록 단계) — 200~255 는 모든 스테이트에서 빈 칸
  ;   → 256+250 = 흰색, 256+251 = 검정을 그릴 때마다 써 두고 획 32→250·그림자 18→251
  mov.l #0x25F007E8,r1
  mov.l #0x80FFFFFF,r0
  mov.l r0,@r1
  mov.l #0x80000000,r0
  mov.l r0,@(4,r1)
  mov.l #0x80202020,r0
  mov.l r0,@(8,r1)
  ; (12-10 5차, 하스피 «배경 1번»: 256+252 = 진한 회색 받침, 띠 빈 곳 0→252 — HUD 층이 반투명이라 비치는 어두운 띠)
  mov.l #0x0607005C,r8
  mov.l @r8,r3
  mov.l #{XG_CY0},r0
  mulu.w r0,r12
  sts macl,r0
  add r0,r3
  mov #{XG_ROWS},r4
xgf_row:
  mov r3,r5
  mov r12,r6
xgf_col:
  ; 12-10 실기 «흐린 배경만 보이고 자막 안 나옴»: 글자 본색 32·테두리 18 이 HUD 팔레트에서 거의 검정(받침 1 도 검정)
  ;   → 본색 32 를 HUD 글자색 2(밝은 회색, HUD 글자가 쓰는 번호)로
  ; 12-10 2차: CRAM 은 모드 2(4 B 색) — 1번 = 밝은 연두(받침이 «흐린 배경»으로 보이고 글자 묻힘). HUD 팔레트에 어두운 색 없음
  ;   → 받침 없이(0 = 투명 그대로) HUD 글자처럼 2번 청록 + 18번 테두리
  ; 12-10 3차(실기 스샷 «어두운 녹색이라 안 보임»): HUD 글자 = 획 16(밝은 초록) + 오른쪽·아래 그림자 2 → 똑같이 획 32→16, 그림자 18→2
  mov.b @r5,r0
  tst r0,r0
  bf xgf_c
  mov #-4,r0
  bra xgf_n
  mov.b r0,@r5
xgf_c:
  cmp/eq #32,r0
  bf xgf_s
  mov #-6,r0
  bra xgf_n
  mov.b r0,@r5
xgf_s:
  cmp/eq #18,r0
  bf xgf_n
  mov #-5,r0
  mov.b r0,@r5
xgf_n:
  dt r6
  bf/s xgf_col
  add #1,r5
  dt r4
  bf/s xgf_row
  add r12,r3
xg_ret:
  mov.l #xg_svf,r1
  mov.l @r1,r0
  tst r0,r0
  bt xg_ret1
  mov #0,r0
  mov.l r0,@r1
  mov.l #xg_sv,r3
  mov.l #0x0607005C,r1
  mov.l @r3,r0
  mov.l r0,@r1
  mov.l @(8,r3),r0
  mov.l r0,@(8,r1)
  mov.l @(12,r3),r0
  mov.l r0,@(12,r1)
xg_ret1:
  mov.l @r15+,r14
  mov.l @r15+,r13
  mov.l @r15+,r12
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  mov.l @r15+,r0
  lds.l @r15+,pr
  rts
  nop

  .pool
'''

VID_ASM = r'''
vid_pos:
  sts.l pr,@-r15
  mov.l r4,@-r15
  mov.l r5,@-r15
  mov.l r6,@-r15
  mov.l r7,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l #vid_cur,r1
  mov #-1,r0
  mov.l r0,@r1
  mov.l #VID_N,r1
  cmp/hs r1,r5
  bt vp_done
  mov r5,r10
  mov.l #vid_tab,r1
  mov r5,r0
  shll2 r0
  shll r0
  add r0,r1
  mov.l @r1,r9
  mov.l @(4,r1),r0
  tst r0,r0
  bt vp_done
  mov r9,r1
  mov.l #2047,r2
  and r2,r1
  add r1,r0
  sub r1,r9
  mov.l #vid_buf,r2
  add r1,r2
  mov.l #vid_base,r3
  mov.l r2,@r3
  mov.l #vid_sz,r1
  mov.l r0,@r1
  mov.l #kv_name,r4
  mov.l #0x0606AC1C,r1
  mov.l @r1,r5
  mov.l #0x0603EAC8,r0
  jsr @r0
  nop
  mov r0,r8
  mov #4,r1
  cmp/hi r1,r8
  bt vp_done
  mov r8,r4
  mov r9,r5
  mov #0,r6
  mov.l #0x0603EC2C,r0
  jsr @r0
  nop
  mov r8,r4
  mov.l #vid_buf,r5
  mov.l #vid_sz,r1
  mov.l @r1,r6
  mov #0,r7
  mov.l #0x0603EDE4,r0
  jsr @r0
  nop
  mov r8,r4
  mov.l #0x0603E5B0,r0
  jsr @r0
  nop
  mov.l #vid_cur,r1
  mov.l r10,@r1
vp_done:
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  mov.l @r15+,r7
  mov.l @r15+,r6
  mov.l @r15+,r5
  mov.l @r15+,r4
  lds.l @r15+,pr
  mov.l #0x06006744,r0
  jmp @r0
  nop

  .pool
vid_frame:
  ; 2026-12-09 깜빡임: 자막 동안 +0x36 높이를 «영상 높이 − 2×띠»로 → 실제 디코더가 아래 띠 줄을 안 씀(자름 = (영상H−H)/16×8, 흉내로 확인)
  ;   띠는 검은 바탕 + 글자를 매 프레임 같은 그림으로
  sts.l pr,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov.l r14,@-r15
  mov r4,r8
  mov r5,r9
  mov.b @(14,r9),r0
  extu.b r0,r12
  shll8 r12
  mov.b @(15,r9),r0
  extu.b r0,r0
  or r0,r12
  mov #0,r13
  mov #0,r14
  mov.l #vid_cur,r1
  mov.l @r1,r10
  mov.l #vid_base,r11
  mov.l @r11,r11
  mov.w @r11,r0
  extu.w r0,r0
  cmp/eq r10,r0
  bf vf_geo
  mov r11,r1
  add #2,r1
vf_find:
  mov.w @r1,r0
  cmp/eq #-1,r0
  bt vf_geo
  extu.w r0,r2
  cmp/hs r2,r12
  bf vf_next
  mov.w @(2,r1),r0
  extu.w r0,r2
  cmp/hs r2,r12
  bt vf_next
  mov.w @(4,r1),r0
  extu.w r0,r13
  bra vf_geo
  add r11,r13
vf_next:
  bra vf_find
  add #6,r1
vf_geo:
  mov r8,r1
  add #0x36,r1
  mov.w @r1+,r0
  extu.w r0,r6
  mov.w @r1+,r0
  extu.w r0,r5
  mov.w @r1+,r0
  extu.w r0,r2
  mov.w @r1+,r0
  extu.w r0,r3
  mov r8,r1
  add #0x40,r1
  mov.l @r1,r4
  mov.l #0x20000000,r0
  or r0,r4
  mov.l #vg,r7
  mov.l r4,@r7
  mov.l r5,@(4,r7)
  mov.l r6,@(8,r7)
  mov.l r2,@(12,r7)
  mov.l r3,@(16,r7)
  mov.b @(8,r9),r0
  extu.b r0,r1
  shll8 r1
  mov.b @(9,r9),r0
  extu.b r0,r0
  or r0,r1
  mov r5,r0
  sub r2,r0
  cmp/hs r0,r1
  bf vf_vw
  mov r0,r1
vf_vw:
  mov.l r1,@(20,r7)
  mov.b @(10,r9),r0
  extu.b r0,r1
  shll8 r1
  mov.b @(11,r9),r0
  extu.b r0,r0
  or r0,r1
  mov r6,r0
  sub r3,r0
  cmp/hs r0,r1
  bf vf_vh
  mov r0,r1
vf_vh:
  mov.l r1,@(24,r7)
  tst r13,r13
  bt vf_call
  mov.b @r13,r0
  extu.b r0,r1
  mov #14,r2
  mulu.w r2,r1
  sts macl,r14
  add #11,r14
  mov #-8,r0
  and r0,r14
  mov.l #vg,r7
  mov.l @(24,r7),r1
  cmp/hi r1,r14
  bf vf_bok
  mov r1,r14
vf_bok:
  ; 2026-12-09 실기: +0x36 줄이기는 디코더 띠(줄무늬)·자막에 영상 조각 → 뺌. 디코드 뒤 매 프레임 띠+글자만
vf_call:
  mov r8,r4
  mov r9,r5
  mov.l #0x060095C4,r0
  jsr @r0
  nop
  tst r14,r14
  bt vf_far
  mov.l #0x0607005C,r1
  mov.l #tsave,r2
  mov #6,r3
vt_s:
  mov.l @r1+,r0
  mov.l r0,@r2
  add #4,r2
  dt r3
  bf vt_s
  mov.l #vg,r7
  mov.l #0x0607005C,r1
  mov.l @r7,r0
  mov.l r0,@r1
  mov #0,r0
  mov.l r0,@(4,r1)
  mov.l @(4,r7),r5
  mov.l #0x04010000,r0
  or r5,r0
  mov.l r0,@(8,r1)
  mov.l @(8,r7),r6
  mov r6,r0
  shll16 r0
  or #15,r0
  mov.l r0,@(12,r1)
  mulu.w r5,r6
  sts macl,r0
  shll r0
  mov.l r0,@(16,r1)
  ; 12-09 실기 «색이 계속 변함»: 색표 덮어쓰기 *(0x06070070) 가 동영상 중엔 풀린 메모리 → 0(글꼴 자체 회색 팔레트, 획 흰색)으로, vf_rest 에서 되돌림
  mov.l #0x06070070,r1
  mov.l @r1,r0
  mov.l r0,@(36,r7)
  mov #0,r0
  mov.l r0,@r1
  mov.l @(16,r7),r12
  mov.l @(24,r7),r0
  add r0,r12
  sub r14,r12
  mov r12,r4
  bsr fill_band
  mov r14,r5
  mov.b @r13+,r0
  extu.b r0,r10
  mov #14,r1
  mulu.w r1,r10
  sts macl,r0
  mov r14,r1
  sub r0,r1
  shlr r1
  add r1,r12
  add #1,r12
  mov r13,r14
vf_line:
  tst r10,r10
  bt vf_rest
  mov #0,r4
  mov r14,r5
  mov.l #0x0600AA40,r0
  jsr @r0
  nop
  mov r0,r11
  mov.l #vg,r7
  mov.l @(20,r7),r1
  mov.l @(12,r7),r13
  cmp/hs r11,r1
  bf vf_x
  mov r1,r0
  sub r11,r0
  shlr r0
  add r0,r13
vf_x:
  add #-4,r15
  mov.l r14,@r15
  mov #0,r4
  mov r13,r5
  mov r12,r6
  mov #0,r7
  mov.l #0x0600AC24,r0
  jsr @r0
  nop
  add #4,r15
vf_skip:
  mov.b @r14+,r0
  tst r0,r0
  bf vf_skip
  add #14,r12
  bra vf_line
  add #-1,r10
vf_far:
  bra vf_ret
  nop
vf_rest:
  ; 2026-12-09 실기 «자막 깨짐»: draw_text 가 글자 칸 빈 곳을 0(투명)으로 씀 → 지우지 않은 프레임버퍼의 옛 자막이 비침. 띠 안 0 → 0x8000
  mov.l #vg,r3
  mov.l @(28,r3),r4
  mov.l @(32,r3),r5
  mov.l @(4,r3),r6
  mulu.w r6,r4
  sts macl,r0
  mov.l @(12,r3),r1
  add r1,r0
  shll r0
  mov.l @r3,r7
  add r0,r7
  shll r6
  mov.l @(20,r3),r1
  mov.l #0x8000,r2
fx_row:
  mov r7,r3
  mov r1,r4
fx_col:
  mov.w @r3,r0
  extu.w r0,r0
  tst r0,r0
  bf fx_n
  mov.w r2,@r3
fx_n:
  dt r4
  bf/s fx_col
  add #2,r3
  add r6,r7
  dt r5
  bf fx_row
  mov.l #vg,r3
  mov.l @(36,r3),r0
  mov.l #0x06070070,r1
  mov.l r0,@r1
  mov.l #tsave,r1
  mov.l #0x0607005C,r2
  mov #6,r3
vt_r:
  mov.l @r1+,r0
  mov.l r0,@r2
  add #4,r2
  dt r3
  bf vt_r
vf_ret:
  mov.l @r15+,r14
  mov.l @r15+,r13
  mov.l @r15+,r12
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  lds.l @r15+,pr
  rts
  nop

  .pool
fill_band:
  mov.l #vg,r3
  mov.l r4,@(28,r3)
  mov.l r5,@(32,r3)
  mov.l @(4,r3),r6
  mulu.w r6,r4
  sts macl,r0
  mov.l @(12,r3),r1
  add r1,r0
  shll r0
  mov.l @r3,r7
  add r0,r7
  shll r6
  mov.l @(20,r3),r1
  mov.l #0x8000,r2
fb_row:
  mov r7,r3
  mov r1,r4
fb_col:
  mov.w r2,@r3
  dt r4
  bf/s fb_col
  add #2,r3
  add r6,r7
  dt r5
  bf fb_row
  rts
  nop

  .pool
'''

def asm_source(nlead):
    ft = ''.join('  .long 0x%08X\n  .long 0x%02X%02X%02X00\n' % (k, a, b, c) for k, a, b, c in FONT_TAB)
    ft += '  .long 0\n  .long 0x%02X%02X%02X00\n' % FONT_DEF
    L0 = kocodec.LEAD0; L1 = L0 + nlead
    CLR_ADDR = SUB_BMP + CLR_Y0 * 640 + CLR_X0 * 2; CLR_ROWS = CLR_Y1 - CLR_Y0; CLR_HW = CLR_X1 - CLR_X0
    L0s, L1s, mL0, NTs = (L0 - 256 if L0 >= 128 else L0), (L1 - 256 if L1 >= 128 else L1), -L0 & 0xFF, (kocodec.NT - 256 if kocodec.NT >= 128 else kocodec.NT)
    s8 = lambda v: v - 256 if v >= 128 else v
    return f'''
entry:
  mov.l #0x{STRK_PTR:08X},r1
  mov.l r0,@r1
  mova anchor0,r0
  bra after_anchor
  nop
  nop
anchor0:
  .long 0
after_anchor:
  mov.l #ANCHOR_OFF,r1
  sub r1,r0
  mov r0,r6
  mov.l #off:relocated,r1
  add r6,r1
  mov.l @r1,r2
  tst r2,r2
  bf done
  mov #1,r2
  mov.l r2,@r1
  mov.l #off:reltab,r1
  add r6,r1
rel_loop:
  mov.l @r1+,r2
  tst r2,r2
  bt rel_done
  add r6,r2
  mov.l @r2,r3
  add r6,r3
  bra rel_loop
  mov.l r3,@r2
rel_done:
  mov.l #GLYPH_OFF,r2
  add r6,r2
  mov.l #off:gptr,r1
  add r6,r1
  mov.l r2,@r1
  mov.l #SUB_OFF,r2
  add r6,r2
  mov.l #off:sptr,r1
  add r6,r1
  mov.l r2,@r1
  mov.l #off:ptab,r1
  add r6,r1
p_loop:
  mov.l @r1+,r2
  tst r2,r2
  bt p_done
  mov.l @r1+,r3
p_copy:
  mov.w @r1+,r0
  mov.w r0,@r2
  add #2,r2
  dt r3
  bf p_copy
  bra p_loop
  nop
p_done:
  mov.l #0xFFFFFE92,r1
  mov.b @r1,r0
  or #0x10,r0
  mov.b r0,@r1
done:
  rts
  nop

  .pool
blit_hook:
  extu.b r5,r5
  mov #{s8(LEADIDX0)},r1
  extu.b r1,r1
  cmp/hs r1,r5
  bf b_norm
  mov #{s8(LEADIDX0 + nlead)},r1
  extu.b r1,r1
  cmp/hs r1,r5
  bt b_norm
  mov r5,r2
  add #-128,r2
  add #{-(LEADIDX0 - 128)},r2
  mov.b @(1,r14),r0
  extu.b r0,r0
  mov #{0x88 - 0x20},r1
  cmp/hi r1,r0
  add #-1,r0
  bf b_t1
  add #-1,r0
b_t1:
  mov #{s8(kocodec.NT)},r1
  extu.b r1,r1
  mulu.w r1,r2
  sts macl,r2
  add r0,r2
  add #1,r14
  bra kr_rec
  mov r2,r5
b_norm:
  mov.w @(6,r4),r0
  extu.w r0,r1
  cmp/hs r1,r5
  bf b_ok
  rts
  mov #0,r0
b_ok:
  mov.l @(20,r4),r1
  mov r5,r0
  shll r0
  add #4,r0
  mov.w @(r0,r1),r0
  extu.w r0,r0
  rts
  add r4,r0

  .pool
measure:
  mov.l #0x06070058,r1
  mov.l @r1,r1
  extu.b r4,r4
  shll2 r4
  mov r4,r0
  mov.l @(r0,r1),r4
  mov.l @(20,r4),r6
  add #4,r6
  mov #0,r7
m_loop:
  mov.b @r5+,r0
  extu.b r0,r0
  mov #0x20,r1
  cmp/hs r1,r0
  bf m_done
  mov #{s8(L0)},r1
  extu.b r1,r1
  cmp/hs r1,r0
  bf m_norm
  mov #{s8(L1)},r1
  extu.b r1,r1
  cmp/hs r1,r0
  bt m_norm
  mov.b @r5+,r0
  tst r0,r0
  bf/s m_loop
  add #{KW},r7
  rts
  mov r7,r0
m_norm:
  add #-32,r0
  shll r0
  mov.w @(r0,r6),r0
  extu.w r0,r0
  mov.w @(r0,r4),r0
  extu.w r0,r0
  bra m_loop
  add r0,r7
m_done:
  rts
  mov r7,r0

  .pool
conv:
  mov.l @(4,r4),r2
  mov.l @r4,r5
  mov.l @(20,r2),r6
  add #4,r6
  mov.l #0x0606FFB0,r3
  mov #0,r7
  mov #0,r4
c_loop:
  mov.b @r5+,r0
  extu.b r0,r0
  mov #0x20,r1
  cmp/hs r1,r0
  bf c_done
  mov #{s8(L0)},r1
  extu.b r1,r1
  cmp/hs r1,r0
  bf c_norm
  mov #{s8(L1)},r1
  extu.b r1,r1
  cmp/hs r1,r0
  bt c_norm
  add #-32,r0
  mov.b r0,@r3
  add #1,r3
  mov.b @r5+,r0
  add #-32,r0
  mov.b r0,@r3
  add #1,r3
  add #2,r7
  bra c_loop
  add #{KW},r4
c_norm:
  add #-32,r0
  mov.b r0,@r3
  add #1,r3
  add #1,r7
  extu.b r0,r0
  shll r0
  mov.w @(r0,r6),r0
  extu.w r0,r0
  mov.w @(r0,r2),r0
  extu.w r0,r0
  bra c_loop
  add r0,r4
c_done:
  mov r4,r1
  rts
  mov r7,r0

  .pool
wrap_step:
  mov r1,r0
  mov #{s8(L0)},r2
  extu.b r2,r2
  cmp/hs r2,r0
  bf w_norm
  mov #{s8(L1)},r2
  extu.b r2,r2
  cmp/hs r2,r0
  bt w_norm
  add #-32,r0
  mov.b r0,@r7
  add #1,r7
  mov.b @r3+,r0
  extu.b r0,r0
  add #-32,r0
  bra w_out
  add #{KW},r6
w_norm:
  add #-32,r1
  mov r1,r0
  cmp/pl r0
  bt w_pos
  mov #0,r0
  mov r3,r5
  add #-1,r5
w_pos:
  mov.l @(20,r4),r2
  mov r0,r1
  shll r1
  add r2,r1
  add #4,r1
  mov.w @r1,r1
  extu.w r1,r1
  add r4,r1
  mov.w @r1+,r2
  extu.w r2,r2
  mov.w @r1,r1
  extu.w r1,r1
  add r1,r2
  add r2,r6
w_out:
  mov.b r0,@r7
  mov.l #0x0600B682,r2
  jmp @r2
  nop

  .pool
ch_entry:
  extu.b r7,r0
  mov.l #ch_pend,r1
  mov.l @r1,r2
  tst r2,r2
  bt ch_lead
  mov #0x21,r3
  cmp/hs r3,r0
  bf ch_lead
  mov #-1,r3
  extu.b r3,r3
  cmp/eq r3,r0
  bt ch_lead
  mov #-120,r3
  extu.b r3,r3
  cmp/eq r3,r0
  bf ch_trail
ch_lead:
  mov #{L0s},r2
  extu.b r2,r2
  cmp/hs r2,r0
  bf ch_norm
  mov #{L1s},r2
  extu.b r2,r2
  cmp/hs r2,r0
  bt ch_norm
  mov.l r0,@r1
  mov.l r5,@(4,r1)
  rts
  mov.l r6,@(8,r1)
ch_trail:
  mov #-120,r3
  extu.b r3,r3
  cmp/hi r3,r0
  add #-33,r0
  bf ch_t1
  add #-1,r0
ch_t1:
  add #-128,r2
  add #{-(L0 - 128)},r2
  mov #{NTs},r3
  extu.b r3,r3
  mulu.w r3,r2
  sts macl,r2
  add r0,r2
  mov.l r2,@(12,r1)
  mov #1,r2
  mov.l r2,@(16,r1)
  mov #0,r2
  mov.l r2,@r1
  mov.l @(4,r1),r5
  mov.l @(8,r1),r6
  mov #0x21,r7
ch_norm:
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  sts.l pr,@-r15
  mov.l #0x0600AC98,r0
  jmp @r0
  nop

  .pool
ch_rec:
  mov.l #ch_pend,r1
  mov.l @(16,r1),r0
  tst r0,r0
  bt cr_norm
  mov #0,r0
  mov.l r0,@(16,r1)
  mov r8,r4
  bra kr_rec
  mov.l @(12,r1),r5
cr_norm:
  mov.l @(20,r8),r1
  mov r9,r0
  shll r0
  add #4,r0
  mov.w @(r0,r1),r0
  extu.w r0,r0
  rts
  add r8,r0

  .pool
tw_scan:
  mov.l #0x060703A0,r1
  mov.l @r1,r1
  mov.b @(4,r1),r0
  extu.b r0,r1
  mov #0,r2
ts_loop:
  cmp/hs r1,r2
  bt ts_end
  mov r4,r0
  mov.b @(r0,r2),r3
  extu.b r3,r3
  tst r3,r3
  bt ts_norm0
  add #1,r2
  mov #{L0s},r0
  extu.b r0,r0
  cmp/hs r0,r3
  bf ts_loop
  mov #{L1s},r0
  extu.b r0,r0
  cmp/hs r0,r3
  bt ts_loop
  bra ts_loop
  add #1,r2
ts_end:
  cmp/eq r1,r2
  bf ts_trail
  extu.b r5,r3
  mov #{L0s},r0
  extu.b r0,r0
  cmp/hs r0,r3
  bf ts_norm0
  mov #{L1s},r0
  extu.b r0,r0
  cmp/hs r0,r3
  bt ts_norm0
  rts
  mov #1,r0
ts_trail:
  rts
  mov #2,r0
ts_norm0:
  rts
  mov #0,r0

  .pool
tw_char:
  add r9,r1
  extu.w r1,r9
  mov r15,r3
  sts.l pr,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r13,@-r15
  mov.l r14,@-r15
  mov r3,r14
  extu.b r4,r10
  mov r5,r11
  mov r7,r13
  mov r14,r4
  mov.l #tw_scan,r0
  jsr @r0
  mov r13,r5
  cmp/eq #1,r0
  bt tc_lead
  cmp/eq #2,r0
  bt tc_trail
  mov r10,r4
  mov r11,r5
  mov r9,r6
  mov.l #0x0600AC8C,r0
  jsr @r0
  mov r13,r7
  bra tc_out
  nop
tc_trail:
  add #-1,r1
  mov r14,r0
  mov.b @(r0,r1),r7
  bra tc_pair
  add #-{KW},r11
tc_lead:
  add #1,r1
  mov r14,r0
  mov.b @(r0,r1),r0
  mov r13,r7
  mov r0,r13
tc_pair:
  mov r10,r4
  mov r11,r5
  mov.l #0x0600AC8C,r0
  jsr @r0
  mov r9,r6
  mov r10,r4
  mov r11,r5
  mov r9,r6
  mov.l #0x0600AC8C,r0
  jsr @r0
  mov r13,r7
  mov.l #0x06070058,r1
  mov.l @r1,r1
  mov r10,r0
  shll2 r0
  mov.l @(r0,r1),r1
  mov.b @(11,r1),r0
  extu.b r0,r0
  mov r11,r12
  add #{KW},r12
  sub r0,r12
tc_out:
  mov.l @r15+,r14
  mov.l @r15+,r13
  mov.l @r15+,r11
  mov.l @r15+,r10
  lds.l @r15+,pr
  mov.l #0x06068419,r8
  mov.b @r8,r1
  mov.l #0x0601C6E4,r0
  jmp @r0
  nop

  .pool
tw_copy:
  sts.l pr,@-r15
  mov.l r4,@-r15
  mov.l #0x0604F9B4,r0
  jsr @r0
  nop
  mov.l @r15+,r4
  mov.l r0,@-r15
  mov.l #0x060703A0,r1
  mov.l @r1,r1
  mov.b @(4,r1),r0
  cmp/eq #-1,r0
  bt tcp_out
  extu.b r0,r0
  mov.b @(r0,r4),r5
  mov.l #tw_scan,r0
  jsr @r0
  nop
  cmp/eq #1,r0
  bf tcp_out
  mov.l #0x060703A0,r1
  mov.l @r1,r1
  mov.b @(4,r1),r0
  add #1,r0
  mov.b r0,@(4,r1)
  mov.l #tw_flag,r1
  mov #1,r0
  mov.l r0,@r1
tcp_out:
  mov.l @r15+,r0
  lds.l @r15+,pr
  rts
  nop

  .pool
tw_draw:
  mov.l #tw_flag,r1
  mov.l @r1,r0
  tst r0,r0
  bt td_go
  mov #0,r0
  mov.l r0,@r1
  mov.l #0x060703A0,r1
  mov.l @r1,r1
  mov.b @(4,r1),r0
  add #-1,r0
  mov.b r0,@(4,r1)
td_go:
  mov.l #0x0600ABDC,r0
  jmp @r0
  nop

  .pool
sb_entry:
  sts.l pr,@-r15
  bsr sub_update
  nop
  lds.l @r15+,pr
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov.l #0x060164C8,r0
  jmp @r0
  nop

  .pool
sub_update:
  sts.l pr,@-r15
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l #0x06067D10,r1
  mov.l @r1,r1
  tst r1,r1
  bt su_off
  mov.l @(16,r1),r8
  tst r8,r8
  bt su_off
  mov.b @(1,r8),r0
  extu.b r0,r0
  cmp/eq #2,r0
  bf su_off
  mov.l #0x0607583C,r1
  mov.l @r1,r0
  cmp/eq #2,r0
  bf su_off
  mov.w @(6,r8),r0
  extu.w r0,r9
  mov #{NCLIP},r1
  cmp/hs r1,r9
  bt su_off
  mov.l #0x06075838,r1
  mov.l @r1,r10
  mov.l #sptr,r11
  mov.l @r11,r11
  mov r9,r0
  shll2 r0
  mov.l @(r0,r11),r1
  tst r1,r1
  bt su_off
  add r11,r1
  mov #-1,r2
su_loop:
  mov.l @r1,r4
  mov r4,r0
  cmp/eq #-1,r0
  bt su_found
  cmp/hs r4,r10
  bf su_next
  mov.l @(4,r1),r5
  cmp/hs r5,r10
  bt su_next
  bra su_found
  mov r1,r2
su_next:
  bra su_loop
  add #12,r1
su_found:
  mov.l #sub_last,r1
  mov.l @r1,r3
  cmp/eq r2,r3
  bt su_ret
  mov.l r2,@r1
  bsr sub_clear
  nop
  mov.l #sub_last,r1
  mov.l @r1,r2
  mov r2,r0
  cmp/eq #-1,r0
  bt su_ret
  mov.l @(8,r2),r9
  add r11,r9
  mov.b @r9+,r10
  extu.b r10,r10
  mov.l #{SUB_Y0},r11
su_dl:
  tst r10,r10
  bt su_ret
  mov.b @r9+,r5
  extu.b r5,r5
  add #-4,r15
  mov.l r9,@r15
  mov #{SUB_FONT},r4
  mov r11,r6
  mov #0,r7
  mov.l #0x0600AC24,r0
  jsr @r0
  nop
  add #4,r15
su_skip:
  mov.b @r9+,r0
  tst r0,r0
  bf su_skip
  add #{SUB_LH},r11
  bra su_dl
  add #-1,r10
su_off:
  mov.l #sub_last,r1
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt su_ret
  mov #-1,r0
  mov.l r0,@r1
  bsr sub_clear
  nop
su_ret:
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  mov.l @r15+,r8
  lds.l @r15+,pr
  rts
  nop

  .pool
sub_clear:
  mov.l #{CLR_ADDR},r1
  mov #{CLR_ROWS},r2
  mov.l #{CLR_HW},r6
  mov.l #640,r5
  mov #0,r0
sc_row:
  mov r1,r3
  mov r6,r4
sc_col:
  mov.w r0,@r3
  add #2,r3
  dt r4
  bf sc_col
  add r5,r1
  dt r2
  bf sc_row
  rts
  nop

  .pool
sub_tick:
  sts.l pr,@-r15
  mov.l r4,@-r15
  mov.l r5,@-r15
  mov.l r6,@-r15
  mov.l r7,@-r15
  mov.l #0x06067D10,r1
  mov.l @r1,r1
  tst r1,r1
  bt st_off
  mov.l @(4,r1),r0
  mov.l #{SF_SCREEN},r2
  cmp/eq r2,r0
  bt st_ret
st_off:
  mov.l #sub_last,r1
  mov.l @r1,r0
  cmp/eq #-1,r0
  bt st_ret
  mov #-1,r0
  mov.l r0,@r1
  bsr sub_clear
  nop
st_ret:
  mov.l @r15+,r7
  mov.l @r15+,r6
  mov.l @r15+,r5
  mov.l @r15+,r4
  lds.l @r15+,pr
  mov.l #0x0601BC98,r0
  jmp @r0
  nop

  .pool
kr_rec:
  mov.l r8,@-r15
  mov.l r9,@-r15
  mov.l r10,@-r15
  mov.l r11,@-r15
  mov.l r12,@-r15
  mov.l r13,@-r15
  mov.l @(8,r4),r1
  mova ftab,r0
  mov r0,r2
ft_loop:
  mov.l @r2,r3
  tst r3,r3
  bt ft_hit
  cmp/eq r1,r3
  bt ft_hit
  bra ft_loop
  add #8,r2
ft_hit:
  mov.b @(4,r2),r0
  extu.b r0,r8
  mov.b @(5,r2),r0
  extu.b r0,r9
  mov.b @(6,r2),r0
  extu.b r0,r10
  mov.b @(8,r4),r0
  extu.b r0,r11
  mova recbuf,r0
  mov r0,r12
  mov #{KW},r1
  mov.w r1,@r12
  mov #0,r0
  mov.w r0,@(2,r12)
  mov r12,r2
  add #4,r2
  mov r11,r1
  shll r1
  mov r1,r3
  shll r1
  add r3,r1
k_clr:
  mov.b r0,@r2
  add #1,r2
  dt r1
  bf k_clr
  mov.l #gptr,r6
  mov.l @r6,r6
  mov r5,r1
  shll2 r1
  shll r1
  mov r1,r3
  shll r1
  add r3,r1
  add r1,r6
  mov #0,r7
  mov #0,r5
k_row:
  mov.w @r6+,r1
  extu.w r1,r1
  mov r7,r2
  shlr r2
  mov r1,r3
  not r3,r3
  and r3,r2
  mov r1,r7
  mov r10,r3
  add r5,r3
  cmp/hs r11,r3
  bt k_next
  mov r3,r0
  shll r0
  mov r0,r3
  shll r0
  add r3,r0
  add #4,r0
  add r12,r0
  mov r0,r3
  shll16 r1
  shll16 r2
  mov #6,r4
k_pix:
  mov #0,r0
  shll r2
  bf k_p1
  mov r9,r0
k_p1:
  shll r1
  bf k_p2
  mov r8,r0
k_p2:
  shll2 r0
  shll2 r0
  mov r0,r13
  mov #0,r0
  shll r2
  bf k_p3
  mov r9,r0
k_p3:
  shll r1
  bf k_p4
  mov r8,r0
k_p4:
  or r13,r0
  mov.b r0,@r3
  add #1,r3
  dt r4
  bf k_pix
k_next:
  add #1,r5
  mov #12,r0
  cmp/hs r0,r5
  bf k_row
  mov r12,r0
  mov.l @r15+,r13
  mov.l @r15+,r12
  mov.l @r15+,r11
  mov.l @r15+,r10
  mov.l @r15+,r9
  rts
  mov.l @r15+,r8
  .pool
anchor:
ftab:
{ft}recbuf:
''' + '  .long 0\n' * ((4 + 6 * 16 + 3) // 4) + '''sub_last:
  .long 0xFFFFFFFF
sptr:
  .long 0
tw_flag:
  .long 0
ch_pend:
  .long 0
  .long 0
  .long 0
  .long 0
  .long 0
gptr:
  .long 0
relocated:
  .long 0
''' + VID_ASM.replace('VID_N', str(VID_N)) + xa_asm() + vid_data_asm()


def run_patches():
    """(목적 주소, 원본 바이트, 새 바이트 + 훅 라벨 위치) — 모두 4바이트 정렬 시작·길이"""
    H = lambda *ws: b''.join(struct.pack('>H', w) for w in ws)
    return [
        # 블리터: A614 원본 유지, A616~ = R4=글꼴(R1), JSR blit_hook(R5=번호), 0 이면 건너뛰기(A7B8), 아니면 R13=레코드, R2=R15
        (0x0600A614, 0x28, H(0x51FB, 0x6413, 0xD003, 0x400B, 0x6533, 0x2008, 0x8904, 0xA005, 0x6D03, 0x0009),
         'blit_hook', H(0xA0C4, 0x0009, 0x62F3, 0x0009, 0x0009, 0x0009, 0x0009, 0x0009)),
        # 폭 재기 AA40: JMP measure
        (0x0600AA40, 0x0C, H(0xD001, 0x402B, 0x0009, 0x0009), 'measure', b''),
        # 줄 변환 AA90: 원본 ADD #-12,R15 유지, R4=R8, JSR conv → R6 개수, R10 폭, BRA AACE
        (0x0600AA90, 0x14, H(0x7FF4, 0x6483, 0xD002, 0x400B, 0x0009, 0x6603, 0xA017, 0x6A13), 'conv', b''),
        # 줄바꿈 B654: 원본 B654(MOV #-1,R0, 앞 BRA 지연 슬롯) 유지, B656 = JMP wrap_step(복귀 B682)
        (0x0600B654, 0x0C, H(0xE0FF, 0xD201, 0x422B, 0x0009), 'wrap_step', b''),
        # 한 글자 0x0600AC8C 입구: JMP ch_entry(앞 바이트 = 위치 기억 후 복귀 / 뒤 바이트 = x·y 되살려 본체로, 프롤로그 대신 수행 → AC98)
        (0x0600AC8C, 0x0C, H(0xD001, 0x402B, 0x0009, 0x0009), 'ch_entry', b''),
        # 한 글자 레코드 계산 AD18: JSR ch_rec(R8 글꼴, R9 번호) → R3, R9=R15(+22), R0=0x0600B760(원 리터럴 AEF8), R2=R15
        # Strike Files 단계 함수 0x060164BC 입구: JMP sb_entry(sub_update 후 원 프롤로그 → 0x060164C8)
        (0x060164BC, 0x0C, H(0xD001, 0x402B, 0x0009, 0x0009), 'sb_entry', b''),
        (0x0600AD18, 0x1C, H(0xD003, 0x400B, 0x0009, 0x6303, 0xA004, 0x69F3, 0x0009, 0x0009), 'ch_rec', H(0x7916, 0xD072, 0x62F3, 0x6131)),
        # 2026-12-09 작전 소개 타자기(0x0601C5D0): 글자 찍는 호출 C6D8~C6E3 → JMP tw_char(앞 바이트 = 음절 통째, 뒤 바이트 = 앞 칸에 음절 다시, 커서 = 음절 끝) → C6E4
        (0x0601C6D8, 0x0C, H(0xD001, 0x402B, 0x0009, 0x0009), 'tw_char', b''),
        # 다시 그리기 타자기(0x0601C7EC): 문자열 복사 리터럴 → tw_copy(현재 글자가 앞 바이트면 글자 번호 +1), 그리기 리터럴 → tw_draw(되돌림 후 원 함수)
        (0x0601CA14, 0x04, b'', 'tw_copy', b''),
        (0x0601CA18, 0x04, b'', 'tw_draw', b''),
        # 2026-12-09 동영상 자막: 영상 준비 4곳의 항목 위치 함수(0x06006744) 리터럴 → vid_pos, 프레임 디코드 리터럴 → vid_frame
        (0x060071C4, 0x04, b'', 'vid_pos', b''),
        (0x06007454, 0x04, b'', 'vid_pos', b''),
        (0x0600781C, 0x04, b'', 'vid_pos', b''),
        (0x06007AB8, 0x04, b'', 'vid_pos', b''),
        (0x06008340, 0x04, b'', 'vid_frame', b''),
        # 2026-12-09 지도 화면 .xa 무전 자막: XA 재생 0x06046238 안 0x06006730 리터럴 → xa_open(R13 = 클립), SMFD 매 프레임 0x060121CC 리터럴 → xa_frame
        (0x06046318, 0x04, b'', 'xa_open', b''),
        (0x060125B8, 0x04, b'', 'xa_frame', b''),
        (0x06020A68, 0x04, b'', 'xg_tick', b''),   # 12-09 게임 중 무전 자막 (12-10 0x06020A64 → HUD 호출 0x06020A68 로, 깜빡임)
        (0x0600E828, 0x04, b'', 'af_play', b''),   # 12-09 AF 조각 재생(소리 대본 명령) → 판별 짧은 무전 자막
        # 2026-12-09 실기 «음성 끝나면 자막 찌꺼기»: 메뉴 루프 매 프레임 0x0601BC98 리터럴 → sub_tick(Strike Files 화면 아니면 자막 구역 한 번 지움)
        (0x060144D0, 0x04, b'', 'sub_tick', b''),
        # 12-10 3차: 게임 메시지 줄 지우기 호출 6곳 → 자막 중이면 건너뛰기
        (0x0601D8EC, 0x04, b'', 'mclr1', b''), (0x0601D958, 0x04, b'', 'mclr1', b''),
        (0x060240FC, 0x04, b'', 'mclr2', b''), (0x0602419C, 0x04, b'', 'mclr2', b''),
        (0x06025848, 0x04, b'', 'mclr2', b''), (0x06025FD4, 0x04, b'', 'mclr2', b''),
    ]


# 실행 중 패치 자리의 원본(디스어셈으로 확인한 그대로)
ORIG = [
    '51FB7106 6111623C 611D3212 8F0250FB A0C80009 613C311C 52056D03 312C7104 611162F3 611D3D1C',
    '644CE300 D10E6112 44086250',
    '7FF46382 E6005415 6230E51F 612C3156 8F15EA00',
    'E0FF71E0 601F4015 8902E000',
    '2F862F96 2FA62FB6 2FC64F22',
    '2F862F96 2FA62FB6 2FC62FD6',
    '6193311C 638369F3 79165285 D074312C 71046111 62F3611D 331C6131',
    '319C691D 4B0B6693 D83F6180',
    '0604F9B4',
    '0600ABDC',
    '06006744', '06006744', '06006744', '06006744', '060095C4',
    '06006730', '060121CC', '0601D46C', '0600CF70', '0601BC98',
    '0601D980', '0601D980', '0601DE20', '0601DE20', '0601DE20', '0601DE20',
]
ORIG = [o.replace(' ', '') for o in ORIG]

# 2026-12-09 1차 실기 부팅 불가 → load_file 은 «핸들»(0x14 B: +0 문장 구역 시작, +4 조회 함수, +8 개수, +0xC 위치표)을 돌려줌.
#   팩 = 문장 구역 맨 앞이므로 입구 = @(0,핸들). 팩 init 은 R0(핸들)을 원래처럼 0x060678E4 에 저장.
EXE_PATCH = (0x0600BC04, bytes.fromhex('4F22D404D004400BE5016102412B4F2600090009'))


def build(codec):
    exe = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()
    # 실행 중 패치 표(asm .long) — 원본 바이트 검산
    ptab = 'ptab:\n'
    for dst, ln, pre, lab, post in run_patches():
        assert len(pre) % 4 == 0 and (len(pre) + 4 + len(post) == ln or (not post and len(pre) + 4 == ln)), hex(dst)
        assert dst % 4 == 0
        o = dst - EXE_BASE
        body_words = []
        for i in range(0, len(pre), 4): body_words.append('0x%08X' % struct.unpack_from('>I', pre, i)[0])
        body_words.append(lab)
        for i in range(0, len(post), 4): body_words.append('0x%08X' % struct.unpack_from('>I', post, i)[0])
        ptab += '  .long 0x%08X\n  .long %d\n' % (dst, ln // 2) + ''.join('  .long %s\n' % w for w in body_words)
    ptab += '  .long 0\n'
    nlead = codec.nlead
    global VID_TAB, VID_FILE
    global XA_TAB
    VID_TAB, VID_FILE = vid_subs(codec)
    XA_TAB, VID_FILE = xa_subs(codec, VID_FILE)
    global AF_ASM_DATA
    global AF_FILES
    AF_ASM_DATA, AF_FILES = af_subs(codec)
    _w, VID_FILE = wld_subs(codec, VID_FILE)
    AF_ASM_DATA += _w
    od = os.path.join(ROOT, 'work', 'build', 'AF'); os.makedirs(od, exist_ok=True)
    for nm, b in AF_FILES.items(): open(os.path.join(od, nm), 'wb').write(b)
    assert struct.unpack_from('>I', exe, 0x0600E828 - EXE_BASE)[0] == 0x0600CF70
    src0 = asm_source(nlead)

    def asm_at(base, anchor_off, glyph_off, reltab_words):
        s = src0.replace('ANCHOR_OFF', str(anchor_off)).replace('GLYPH_OFF', str(glyph_off)).replace('SUB_OFF', str(glyph_off + 24 * len(codec.chars)))
        s += ptab + 'reltab:\n' + ''.join('  .long %d\n' % w for w in reltab_words) + '  .long 0\n'
        return sh2asm.assemble(s, base)

    # 1차: 크기·라벨 위치 잡기(재배치 표 길이 맞추기 위해 반복)
    nrel = 0; anchor = 0; glyph = 0
    for _ in range(4):
        a = asm_at(0, anchor, glyph, [0] * nrel); b = asm_at(0x10000, anchor, glyph, [0] * nrel)
        assert len(a) == len(b)
        rel = [i for i in range(0, len(a), 4) if struct.unpack_from('>I', b, i)[0] - struct.unpack_from('>I', a, i)[0] == 0x10000]
        # anchor = ftab 라벨 위치: 'mova anchor' 가 가리키는 곳 — 어셈블 결과에서 FONT_TAB 첫 키로 찾음
        anchor = 12                                  # anchor0 = 입구 + 12 (mov.l·mov.l·mova·bra·nop·nop)
        glyph = (len(a) + 3) & ~3
        if len(rel) == nrel and asm_at(0, anchor, glyph, rel) == asm_at(0, anchor, glyph, rel):
            if nrel == len(rel): break
        nrel = len(rel)
    code = asm_at(0, anchor, glyph, rel)
    chk = asm_at(0x10000, anchor, glyph, rel)
    rel2 = [i for i in range(0, len(code), 4) if struct.unpack_from('>I', chk, i)[0] - struct.unpack_from('>I', code, i)[0] == 0x10000]
    # 재배치 표 자체(숫자)는 두 번 어셈블해도 같아야 → rel2 == rel
    assert rel2 == rel, (rel2, rel)
    assert struct.unpack_from('>H', code, 4)[0] == 0xC701 and code[12:16] == bytes(4), 'anchor0 위치'
    code = code + b'\0' * (glyph - len(code))
    gl = b''.join(struct.pack('>12H', *r) for r in codec.glyph_rows())
    pack = code + gl + sub_blob(codec)
    pack += b'\0' * (-len(pack) % 4)
    # 실행 중 패치 원본 검산
    for (dst, ln, pre, lab, post), orig in zip(run_patches(), ORIG):
        o = dst - EXE_BASE
        assert exe[o:o + ln] == bytes.fromhex(orig), ('원본 불일치', hex(dst), exe[o:o + ln].hex())
        assert dst not in (0x0600A614, 0x0600AA90, 0x0600B654) or pre[:2] == exe[o:o + 2], ('보존한 첫 명령 불일치', hex(dst))
    return pack, rel


def fe8_widths():
    """G_FEFNT8 글리프 폭(코드 0x20~) — 자막 줄바꿈용"""
    sys.path.insert(0, HERE); import fon
    f = fon.load(open(os.path.join(ROOT, 'work', 'disc0', 'FRONTEND', 'G_FEFNT8.FON'), 'rb').read())
    return [g[0] for g in f['gl']]


def wrap_px(codec, text, width):
    """공백 기준 줄바꿈(FEFNT8 폭, 한글 12) → 줄 목록(인코딩 전 문자열)"""
    W = fe8_widths()
    cw = lambda c: KW if c in codec.k else (W[0x85 - 0x20] if c == '…' else W[ord(c) - 0x20])
    lines, cur = [], ''
    for word in text.split(' '):
        cand = (cur + ' ' + word) if cur else word
        if sum(cw(c) for c in cand) <= width or not cur:
            cur = cand
        else:
            lines.append(cur); cur = word
    if cur: lines.append(cur)
    return lines


def sub_rows():
    """XA 클립 0~NCLIP-1 자막 — work/tr/ko_xa_*.tsv(위치 xa:클립@시작-끝)"""
    import glob
    rows = {}
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_xa_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('	')
            c, t = k[3:].split('@'); a, b = map(float, t.split('-'))
            if int(c) < NCLIP and v.strip(): rows.setdefault(int(c), []).append((a, b, v))
    for c in rows: rows[c].sort()
    return rows


def sub_blob(codec):
    """[u32 클립별 목록 위치(blob 기준, 0=없음)×NCLIP] + 목록(u32 시작 바이트, u32 끝 바이트, u32 문장 위치)…, 끝 0xFFFFFFFF + 문장(u8 줄 수, 줄마다 NUL 끝)
    시각 → XA 소비 바이트: 초 × 18900 × 128 / 224. 다음 줄까지 1초 안 빈틈은 이어 붙임(깜빡임 방지)."""
    rows = sub_rows()
    B = lambda sec: int(sec * 18900 * 128 / 224)
    head = bytearray(4 * NCLIP); lists = bytearray(); texts = bytearray()
    lists_off = 4 * NCLIP
    ent = []
    W = fe8_widths()
    cw = lambda ch: KW if ch in codec.k else (W[0x85 - 0x20] if ch == '…' else W[ord(ch) - 0x20])
    for c in range(NCLIP):
        if c not in rows: continue
        struct.pack_into('>I', head, 4 * c, lists_off + len(lists))
        rr = rows[c]
        for i, (a, b, v) in enumerate(rr):
            if i + 1 < len(rr) and rr[i + 1][0] - b < 1.0: b = rr[i + 1][0]
            for t0, t1, pg in vid_pages(codec, v, a, b, SUB_W, SUB_LINES):
                tb = bytes([len(pg)])
                for x in pg:
                    w = sum(cw(ch) for ch in x); assert w <= 316, ('자막 줄 폭', c, x)
                    tb += bytes([max(0, (320 - w) // 2)]) + codec.encode(x) + bytes(1)
                ent.append((len(lists), tb))
                lists += struct.pack('>III', B(t0), B(t1), 0)
        lists += struct.pack('>I', 0xFFFFFFFF)
    base_text = lists_off + len(lists)
    for lo, tb in ent:
        struct.pack_into('>I', lists, lo + 8, base_text + len(texts)); texts += tb
    return bytes(head + lists + texts)


def make_strktext(codec, ko):
    d = open(os.path.join(ROOT, 'work', 'disc0', 'STRKTEXT.IDF'), 'rb').read()
    items = sidf.read(d)
    new = []
    for i, it in enumerate(items):
        k = 'STRKTEXT:%d' % i
        new.append(codec.encode(ko[k]) + b'\0' if k in ko and ko[k] else it)
    return new


def write_sidf_with_pack(items, pack):
    n = len(items); base = 12 + 8 * n
    assert base % 4 == 0
    head = bytearray(b'SIDF' + struct.pack('>II', base, n)); body = bytearray(pack); o = len(pack)
    for it in items:
        head += struct.pack('>II', o, len(it)); body += it; o += len(it)
    out = head + body
    out += b'\0' * (4 - len(out) % 4)
    return bytes(out)


if __name__ == '__main__':
    import glob
    sys.stdout.reconfigure(encoding='utf-8')
    codec = kocodec.Codec()
    ko = {}
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t'); ko[k] = v
    pack, rel = build(codec)
    items = make_strktext(codec, ko)
    out = write_sidf_with_pack(items, pack)
    od = os.path.join(ROOT, 'work', 'build'); os.makedirs(od, exist_ok=True)
    open(os.path.join(od, 'STRKTEXT.IDF'), 'wb').write(out)
    open(os.path.join(od, VID_FILE_NAME), 'wb').write(VID_FILE)
    print('동영상·무전 자막 %s %d B (영상 %d개, .xa 무전 %d개)' % (VID_FILE_NAME, len(VID_FILE), sum(1 for t in VID_TAB if t[1]), len(XA_TAB)))
    # SMFD 임무 설명 5개 — 문장만 한글(그림은 상주 팩), 크기는 줄어듦
    for m in ('CRIM', 'DRAC', 'BLKS', 'KHYB', 'KREM'):
        src = open(os.path.join(ROOT, 'work', 'disc0', 'SMFD', m + 'TEXT.IDF'), 'rb').read()
        its = sidf.read(src); new = []
        for i, it in enumerate(its):
            k = '%sTEXT:%d' % (m, i)
            new.append(codec.encode(ko[k]) + bytes(1) if ko.get(k) else it)
        b = sidf.write(new)
        assert sidf.read(b) == new
        open(os.path.join(od, m + 'TEXT.IDF'), 'wb').write(b)
        print('  %sTEXT.IDF %d → %d B' % (m, len(src), len(b)))
    # 되읽기: 팩 뒤 문장이 그대로
    back = sidf.read(out)
    assert back == items
    print('팩 %d B (코드 %d, 글리프 %d자), 재배치 %d, STRKTEXT %d B (원본 %d)' % (len(pack), len(pack) - 24 * len(codec.chars), len(codec.chars), len(rel), len(out), 9644))
