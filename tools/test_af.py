# -*- coding: utf-8 -*-
"""AF(판별 짧은 무전) 자막 흉내 검산 (2026-12-09) — 게임 중 스테이트 rg(CRIMEA.AF1 이 VRAM 0x25E10000 에 실림) 위에서
  새 팩 init → af_play(리터럴 0x0600E828) → 원 재생 0x0600CF70 은 흉내(목소리 구조체 *(0x0607584C) 열쇠·재생 표시·시작 위치만 채움),
  조각 찾기 0x0600D1AC 는 진짜 코드 → xg_tick 을 위치(+8) 바꿔 가며 → draw_text(0x0600AC24) 로 넘어간 줄 = 번역 쪽인지,
  소리 끝난 뒤 AF_HOLD 프레임 유지 후 지움, 재생 아님(R4≠0)·묶음 0(효과음)은 자막 없음.
  python tools/test_af.py"""
import os, sys, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, r'C:\claude\project\df2-kr-patch\tools')
import sh2sim, kopack, test_poc, test_vid, kocodec

LOAD_AT = 0x060D5240


def setup():
    M, _ = test_poc.mem_from_state('rg', os.path.join(ROOT, 'work', 'states', 'radio_game.state'))
    exe = open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read()
    for a in range(0x06004000, 0x06004000 + len(exe), 4):
        M.w32(a, struct.unpack_from('>I', exe, a - 0x06004000)[0])
    strk = open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()
    hd = LOAD_AT; fa = hd + 0x14
    for i in range(0, len(strk), 4): M.w32(fa + i, struct.unpack_from('>I', strk + bytes(4), i)[0])
    bo, cnt = struct.unpack_from('>II', strk, 4)
    for k, v in enumerate((fa + bo, 0x0603AF70, cnt, fa + 12, 0)): M.w32(hd + 4 * k, v)
    a, b = kopack.EXE_PATCH
    for k, x in enumerate(b): M.w8(a + k, x)
    sp = 0x06003F00 - 4; M.w32(sp, test_poc.STOP)
    c = sh2sim.CPU(M, 0x0600BC0E, {0: hd, 15: sp}, stack_top=sp); c.pr = 0x0600BC0E; c.run(test_poc.STOP)
    return M


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    M = setup(); codec = kocodec.Codec()
    ap = M.r32(0x0600E828); xg = M.r32(0x06020A68)
    assert ap > LOAD_AT and xg > LOAD_AT, '리터럴 패치'
    voice = M.r32(0x0607584C); print('af_play %08X xg_tick %08X 목소리 구조체 %08X' % (ap, xg, voice))
    BASE = 0x25E10000
    af0 = open(os.path.join(ROOT, 'work', 'disc0', 'AUDIO', 'CRIMEA.AF1'), 'rb').read()
    assert bytes(M.r8(BASE + i) for i in range(16)) == af0[:16], 'rg 에 CRIMEA.AF1 이 실려 있어야'
    ko = {l.partition('\t')[0][3:]: l.partition('\t')[2] for l in open(os.path.join(ROOT, 'work', 'tr', 'ko_af.tsv'), encoding='utf-8').read().splitlines()}
    cur = {}
    # 12-10: 재생 0x0600CF70 은 진짜 코드(R4=0 멈춤·그 밖 재생). 소리 칩 시작 0x0600D1E8 만 빈 함수
    test_vid.STUBS.pop(0x0600CF70, None)
    test_vid.STUBS[0x0600D1E8] = lambda c: c.r.__setitem__(0, 0)
    def play(fid, p, bank=1):
        M.w8(voice + 0x1D, 0)
        VBASE[0] += 100000; M.w32(0x060717C4, VBASE[0])
        c = test_vid.call(M, ap, {4: 1, 5: bank, 6: fid, 7: p, 8: 0x88, 13: 0xDD})
        M.w32(voice + 8, M.r32(voice + 4)); return c
    test_vid.STUBS[0x0601D46C] = lambda c: c.r.__setitem__(0, 0x1234)
    drawn = []
    def dt(c):
        p = M.r32(c.r[15]); b = bytearray()
        while M.r8(p): b.append(M.r8(p)); p += 1
        drawn.append(bytes(b))
        M.w8(0x25E60000 + c.r[6] * 320 + 160, 32)          # 12-10: 글자 찍은 것처럼 그 줄에 본색 화소 하나(받침 없어진 뒤 «띠 유지» 확인용)
    test_vid.STUBS[0x0600AC24] = dt
    ok = True
    VBASE = [100000]
    def tick(pos=None):
        M.w32(0x060717C4, VBASE[0] + (pos or 0))
        drawn.clear()
        c = test_vid.call(M, xg, {8: 0x88, 9: 0x99, 10: 0xAA, 11: 0xBB, 12: 0xCC, 13: 0xDD, 14: 0xEE})
        assert c.r[0] == 0x1234 and [c.r[j] for j in range(8, 15)] == [0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE] and c.r[15] == 0x06003F00
        return list(drawn)
    # (파일, 디스크에 들어갈 바이트, 기대: 자막 있음) — AF1 = 꼬리(VRAM) · AF4 = 팩 상주 · 원본 AF1 = 꼬리 없음 → 없음
    newp = lambda nm: os.path.join(ROOT, 'work', 'build', 'AF', nm)
    a4 = open(os.path.join(ROOT, 'work', 'disc0', 'AUDIO', 'CRIMEA.AF4'), 'rb').read()
    cases = [('CRIMEA.AF1 꼬리', 'CRIMEA_AF1', open(newp('CRIMEA.AF1'), 'rb').read(), True),
             ('CRIMEA.AF4 상주', 'CRIMEA_AF4', open(newp('CRIMEA.AF4'), 'rb').read() if os.path.exists(newp('CRIMEA.AF4')) else a4, True),
             ('원본 AF1(꼬리 없음)', 'CRIMEA_AF1', af0, False)]
    for title, nm, data, expect in cases:
        for i in range(0, len(data) + 64, 2): M.w16(BASE + i, struct.unpack_from('>H', data + bytes(66), i)[0])
        fid, hl, tot, n = struct.unpack_from('>HHHH', data, 0)
        cur['hl'] = hl; cur['offs'] = [struct.unpack_from('>H', data, 8 + 6 * k + 4)[0] for k in range(n)] + [tot]
        for p in range(n):
            c = play(fid, p)
            ok &= c.r[15] == 0x06003F00 and c.r[8] == 0x88 and c.r[13] == 0xDD
            v = ko.get('%s_%d' % (nm, p), '')
            exp = [[codec.encode(x) for x in pg] for _, _, pg in kopack.vid_pages(codec, v, 0, 1, kopack.XA_W, kopack.XA_MAXL)] if (v and expect) else []
            seen = []
            size = cur['offs'][p + 1] - cur['offs'][p]
            fr = kopack.af_frames(size, struct.unpack_from('>H', data, 8 + 6 * p)[0])
            for q in range(0, fr, max(1, fr // 40)):
                d = tick(q)
                if d and (not seen or seen[-1] != d): seen.append(d)
            g = seen == exp
            print('%s 조각 %d (%d B) 쪽 %d 그림 %d %s | %s' % (title, p, size, len(exp), len(seen), 'OK' if g else '✗', v[:24])); ok &= g
            M.w8(voice + 0x1D, 0)
            for _ in range(kopack.AF_HOLD + 2): tick(fr + 100000)
    # 소리 끝 → 유지 → 지움(꼬리 있는 AF1 다시)
    data = open(newp('CRIMEA.AF1'), 'rb').read()
    for i in range(0, len(data), 2): M.w16(BASE + i, struct.unpack_from('>H', data + b'\\0', i)[0])
    cur['hl'] = 0x26; cur['offs'] = [0, 14720, 27520, 50202 - 0x26]
    play(1, 0); tick(0)
    M.w8(voice + 0x1D, 0)                                   # 12-10: 재생 표시가 꺼져도(옮기기 끝) 재생 길이 동안은 계속
    band = lambda: any(M.r8(0x25E60000 + kopack.XG_CY0 * 320 + i) for i in range(0, (kopack.XG_CY1 - kopack.XG_CY0) * 320))
    fr0 = kopack.af_frames(14720, struct.unpack_from('>H', data, 8)[0])
    g = all((tick(q), band())[1] for q in range(1, fr0, max(1, fr0 // 20)))
    print('재생 길이 %d 프레임 동안 띠 유지' % fr0, 'OK' if g else '✗'); ok &= g
    k = 0
    while band() and k < 500: tick(fr0 + 100000); k += 1
    g = k in (kopack.AF_HOLD, kopack.AF_HOLD + 1)
    print('끝난 뒤 유지 프레임', k, 'OK' if g else '✗'); ok &= g
    # R4=0(멈춤) → 자막 없음
    for _ in range(kopack.AF_HOLD + 2): tick()
    test_vid.call(M, ap, {4: 0, 5: 1, 6: 1, 7: 0})
    g = tick(0) == []; print('R4=0(멈춤) → 자막 없음', 'OK' if g else '✗'); ok &= g
    # 12-09: rg 의 묶음 0 / 0x91 = CRIMEA.WLD 안 음성 → 이제 WLD 작전 묶음 자막이 나와야 함(test_wld 가 자세히). GFS 읽기 흉내.
    kv = open(os.path.join(ROOT, 'work', 'build', kopack.VID_FILE_NAME), 'rb').read(); io = {'p': 0}
    test_vid.STUBS[0x0603EAC8] = lambda c: c.r.__setitem__(0, 1)
    test_vid.STUBS[0x0603EC2C] = lambda c: io.__setitem__('p', c.r[5])
    def _rd(c):
        for i, x in enumerate(kv[io['p']:io['p'] + c.r[6]]): M.w8(c.r[5] + i, x)
    test_vid.STUBS[0x0603EDE4] = _rd; test_vid.STUBS[0x0603E5B0] = lambda c: None
    fa = test_vid.call(M, 0x0600D1AC, {4: 0, 5: 0x91}).r[0]
    hl = M.r16(fa + 2) >> 0; cur['hl'] = M.r16(fa + 2); cur['offs'] = [0, 1 << 15]
    BASE0 = BASE
    cur['hl'] = M.r16(fa + 2); st = fa + cur['hl']
    play(0x91, 0, bank=0)
    g = tick(0) != []; print('묶음 0 / 0x91(CRIMEA.WLD 음성) → 자막 있음', 'OK' if g else '✗'); ok &= g
    print('전부 OK' if ok else '✗ 어긋남')


if __name__ == '__main__':
    main()
