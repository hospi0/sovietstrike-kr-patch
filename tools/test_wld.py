# -*- coding: utf-8 -*-
"""WLD 안 음성(묶음 0) 자막 흉내 검산 (2026-12-09, docs §26) — 하스피 스테이트 af_none(CRIMEA.WLD 음성 0x91 재생 중) 위에서
  새 팩 init → af_play(R5=0, R6=0x91) → 조각 찾기 0x0600D1AC 는 진짜 코드 → wld_find 가 G_DBGFON 에서 CRIMEA 묶음 읽기(GFS 흉내)
  → xg_tick 쪽이 번역과 같은지 · 같은 작전 두 번째는 다시 안 읽음 · 다른 작전 열쇠면 다시 읽음 · 표에 없는 소리는 자막 없음.
  python tools/test_wld.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, r'C:\claude\project\df2-kr-patch\tools')
import sh2sim, kopack, test_poc, test_vid, kocodec, test_af

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    test_af.test_poc.mem_from_state.__defaults__
    _orig = test_poc.mem_from_state
    test_poc.mem_from_state = lambda name, sf: _orig('an', os.path.join(ROOT, 'work', 'states', 'af_none.state'))
    M = test_af.setup(); test_poc.mem_from_state = _orig
    codec = kocodec.Codec()
    # 저장 순간 그리기 대상 = 0x25C10080(프레임 중간) → 자료 경로만 보려고 rg 와 같은 HUD 비트맵 대상으로(0x25E60000, 행 320, 모드 8)
    # 12-10 실기 «새턴 짧은 무전 자막 안 나옴»: 대상을 HUD 로 바꿔 놓고 검사해서 놓침 → 이제 저장 순간 대상(모드 4) 그대로, xg_tick 이 HUD 로 바꿔 그리고 되돌리는지 봄
    MODEP = M.r32(0x0600B2BC)
    tsave = lambda: (tuple(M.r32(0x0607005C + i) for i in range(0, 20, 4)), M.r8(MODEP))
    tg_orig = tsave()
    print('저장 순간 대상 %08X 모드 바이트 %d (그대로 둠)' % (tg_orig[0][0], tg_orig[1]))
    ap = M.r32(0x0600E828); xg = M.r32(0x06020A68); voice = M.r32(0x0607584C)
    vfile = open(os.path.join(ROOT, 'work', 'build', kopack.VID_FILE_NAME), 'rb').read()
    rows = {l.split('\t')[0]: l.split('\t') for l in open(os.path.join(ROOT, 'work', 'voice', 'wld_scan.tsv'), encoding='utf-8').read().splitlines()[1:]}
    ko = {}
    import glob
    for p in glob.glob(os.path.join(ROOT, 'work', 'tr', 'ko_wld_*.tsv')):
        for l in open(p, encoding='utf-8').read().splitlines():
            k, _, v = l.partition('\t')
            if v.strip(): ko[k[4:] if '#' in k else k[4:] + '#0'] = v.strip()
    io = {'pos': 0, 'reads': 0}
    def gopen(c): c.r[0] = 1
    def gseek(c): io['pos'] = c.r[5]; c.r[0] = 0
    def gread(c):
        b = vfile[io['pos']:io['pos'] + c.r[6]]
        for i, x in enumerate(b): M.w8(c.r[5] + i, x)
        io['reads'] += 1; c.r[0] = len(b)
    for a, f in ((0x0603EAC8, gopen), (0x0603EC2C, gseek), (0x0603EDE4, gread), (0x0603E5B0, lambda c: c.r.__setitem__(0, 0))):
        test_vid.STUBS[a] = f
    cur = {}
    # 12-10: 재생 0x0600CF70 은 진짜 코드로(예전 가짜는 «R4=0 이 재생»으로 잘못 흉내 → 실기 0줄을 놓침). 소리 칩 시작 0x0600D1E8 만 빈 함수
    test_vid.STUBS.pop(0x0600CF70, None)
    test_vid.STUBS[0x0600D1E8] = lambda c: c.r.__setitem__(0, 0)
    order = []
    def hud(c):                                              # 12-10 깜빡임: HUD 다시 그리기(층 지움)가 자막보다 먼저여야
        order.append('hud'); c.r[0] = 0x1234
    test_vid.STUBS[0x0601D46C] = hud
    drawn = []; tgt_at_draw = []
    def dt(c):
        p = M.r32(c.r[15]); b = bytearray()
        while M.r8(p): b.append(M.r8(p)); p += 1
        drawn.append(bytes(b)); tgt_at_draw.append(M.r32(0x0607005C)); order.append('draw')
    test_vid.STUBS[0x0600AC24] = dt
    VBASE = [100000]                                         # 12-10: 시간 = VBlank 카운터(0x060717C4), tick(pos) = 자막 켠 뒤 pos 프레임
    def tick(pos=None):
        M.w32(0x060717C4, VBASE[0] + (pos or 0))
        drawn.clear(); tgt_at_draw.clear(); order.clear()
        c = test_vid.call(M, xg, {8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC, 13: 0xDD, 14: 0xEE})
        assert c.r[0] == 0x1234 and c.r[15] == 0x06003F00
        assert tsave() == tg_orig, ('그리기 대상 안 되돌림', tsave())
        assert order[:1] == ['hud'] and order.count('hud') == 1, ('HUD 가 자막보다 먼저 한 번', order)
        assert all(t == 0x25E60000 for t in tgt_at_draw), ['%08X' % t for t in tgt_at_draw]
        return list(drawn)
    # 묶음 0 의 0x91 파일 주소 = 진짜 조각 찾기
    c = test_vid.call(M, 0x0600D1AC, {4: 0, 5: 0x91}); fa = c.r[0]
    wld = open(os.path.join(ROOT, 'work', 'disc0', 'WORLDS', 'CRIMEA.WLD'), 'rb').read()
    print('묶음 0 / 0x91 파일 %08X' % fa)
    ok = True
    import struct as _s
    blk0 = _s.pack('>II', *kopack.WLD_INFO['blk'][0]) if kopack.WLD_INFO else None
    WB = None
    for a in range(0x06000000, 0x06100000, 4):
        if M.r32(a) == 83968 and M.r32(a + 4) == 5800: WB = a; break
    DBG = WB is not None
    def case(title, rid, fid, expect, reads_expect):
        nonlocal ok
        r = rows[rid]; x = int(rid.split('@')[1], 16); n = int(r[2]); hl = 8 + 6 * n; tot = int(r[4])
        src = open(os.path.join(ROOT, 'work', 'disc0', 'WORLDS', rid.split('@')[0] + '.WLD'), 'rb').read()
        blob = struct.pack('>H', fid) + src[x + 2:x + hl + tot]   # 번호 칸은 슬롯 번호로(0x0600D1AC 가 대조) — 열쇠(+2~)는 그대로
        for i in range(0, len(blob) - 1, 2): M.w16(fa + i, struct.unpack_from('>H', blob, i)[0])
        cur.update(base=fa, hl=hl, offs=[int(v) for v in r[5].split(',')] + [tot])
        r0 = io['reads']
        M.w8(voice + 0x1D, 0)                                   # 앞 소리 끝난 뒤 새로 트는 경우
        VBASE[0] += 100000; M.w32(0x060717C4, VBASE[0])
        call = test_vid.call(M, ap, {4: 1, 5: 0, 6: fid, 7: 0, 8: 0x88, 13: 0xDD})
        M.w32(voice + 8, M.r32(voice + 4))
        # 12-10 실기 크래시(소리 대본 처리 중 CD 읽기에서 멈춤) → af_play 안에선 읽기 0 이어야
        assert io['reads'] == r0, ('af_play 안에서 CD 읽음', title)
        if DBG:
            k1 = (M.r16(fa + 2) << 16) | M.r16(fa + 4); k2 = (M.r16(fa + hl + 16) << 16) | M.r16(fa + hl + 18)
            print('   K1 %08X K2 %08X wb_cur %d 목소리 열쇠 %08X 표시 %d' % (k1, k2, M.r32(WB - 4), M.r32(voice + 0x20), M.r8(voice + 0x1D)))
        g0 = call.r[15] == 0x06003F00 and call.r[8] == 0x88 and call.r[13] == 0xDD
        v = ko.get(rid + '#0', '') if expect else ''
        exp = [[codec.encode(t) for t in pg] for _, _, pg in kopack.vid_pages(codec, v, 0, 1, kopack.XA_W, kopack.XA_MAXL)] if v else []
        seen = []
        fr = kopack.af_frames(cur['offs'][1] - cur['offs'][0], int(r[3].split(',')[0]))
        for q in range(0, fr, max(1, fr // 40)):
            d = tick(q)
            if d and (not seen or seen[-1] != d): seen.append(d)
        g = g0 and seen == exp and io['reads'] - r0 == reads_expect
        print('%s: 쪽 %d 그림 %d 읽기 %d %s | %s' % (title, len(exp), len(seen), io['reads'] - r0, 'OK' if g else '✗', v[:30])); ok &= g
        M.w8(voice + 0x1D, 0)
        for _ in range(kopack.AF_HOLD + 2): tick(fr + 100000)
    assert wld[0x37B800:0x37B810] == bytes(M.r8(fa + i) for i in range(16)), '스테이트에 CRIMEA 0x91 이 그 자리'
    case('CRIMEA 0x91(하스피 스테이트 줄) 첫 재생', 'CRIMEA@37B800', 0x91, True, 1)
    case('CRIMEA 0x91 두 번째(다시 안 읽음)', 'CRIMEA@37B800', 0x91, True, 0)
    case('CRIMEA 다른 줄 0xB4(같은 작전)', 'CRIMEA@15E000', 0x91, True, 0)
    case('KHYBER 줄(다른 작전 → 다시 읽음)', 'KHYBER@142800', 0x91, True, 1)
    case('번역 빈 줄(CRIMEA@2D2000) → 없음', 'CRIMEA@2D2000', 0x91, False, 0)
    # 12-10: 0x685C 머리(새로 훑음)·첫/끝 작전(wkb 경계)
    case('BLKSEA 0x685C 줄(첫 작전 → 다시 읽음)', 'BLKSEA@B12800', 0x91, True, 1)
    case('KREMLIN 0x685C 줄(끝 작전 → 다시 읽음)', 'KREMLIN@65D800', 0x91, True, 1)
    case('KREMLIN 같은 작전 다른 줄', 'KREMLIN@A5C000', 0x91, True, 0)
    # 12-10 3차: 같은 쪽이면 다시 안 그림 · 자막 중엔 게임 메시지 줄 지우기(0x0601D980·0x0601DE20) 건너뜀, 자막 없으면 원래대로
    VBASE[0] += 100000; M.w32(0x060717C4, VBASE[0])
    M.w8(voice + 0x1D, 0); test_vid.call(M, ap, {4: 1, 5: 0, 6: 0x91, 7: 0}); M.w32(voice + 8, M.r32(voice + 4))   # 마지막 줄 다시 틀어 자막 켬
    tick(); tick(); d1 = tick()
    cl = []
    test_vid.STUBS[0x0601D980] = lambda c: cl.append(1)
    test_vid.STUBS[0x0601DE20] = lambda c: cl.append(2)
    mc1 = M.r32(0x0601D8EC); mc2 = M.r32(0x060240FC)
    assert M.r32(0x0601D958) == mc1 and M.r32(0x0602419C) == mc2 and M.r32(0x06025848) == mc2 and M.r32(0x06025FD4) == mc2
    test_vid.call(M, mc1, {}); test_vid.call(M, mc2, {}); on = list(cl); cl.clear()
    for _ in range(kopack.AF_HOLD + 2): tick(100000)
    test_vid.call(M, mc1, {}); test_vid.call(M, mc2, {}); off = list(cl)
    g = d1 == [] and on == [] and off == [1, 2]
    print('같은 쪽 다시 그리기 %d · 자막 중 게임 지우기 %s · 자막 끝난 뒤 %s' % (len(d1), on, off), 'OK' if g else '✗'); ok &= g
    print('전부 OK' if ok else '✗ 어긋남')

if __name__ == '__main__':
    main()
