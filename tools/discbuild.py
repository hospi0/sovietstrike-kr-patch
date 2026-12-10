# -*- coding: utf-8 -*-
r"""소비에트 스트라이크 디스크 빌드(2026-12-09, 에어즈 어드벤처 tools/discbuild.py 를 옮김) — 원본 트랙 1 사본에 바꾼 파일을 쓰고 MODE1 EDC/ECC 재계산.
  바꾼 파일: work/build/STRKTEXT.IDF(tools/kopack.py) + 실행 파일 /0. 제자리 패치(kopack.EXE_PATCH, 원본 바이트 검산)
  크기: 원래 섹터 안이면 제자리, 넘치면 옮겨 가는 파일들의 옛 자리 best-fit → 안 맞으면 트랙 1 끝(디렉터리 레코드·PVD 볼륨 크기 갱신).
  출력: dist/build/<디스크 이름>/ (트랙 1 패치본 + 원본 트랙 2·cue 복사), 되읽어 검산.
  python tools/discbuild.py                 → 미리보기(자리 계산만, 아무것도 안 씀)
  python tools/discbuild.py --write [--disc 0,1,2,3] [--install]
    ⛔--write·--install 은 하스피 허락 받고. --install = F:\hospi\roms\ss roms\<디스크 이름>\ 트랙 1 덮어쓰기
"""
import hashlib, os, shutil, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import disc
from cdrom_ecc import recalc_sector

OUT = os.path.join(ROOT, 'dist', 'build')
F_DIR = r'F:\hospi\roms\ss roms'
MAX_SEC = 360000                 # 80분


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for c in iter(lambda: f.read(1 << 22), b''):
            h.update(c)
    return h.hexdigest()


def changes(fs):
    """{디스크 안 경로: 바이트} — 실행 파일 '/0.' 은 원본에 EXE_PATCH 를 씌운 같은 크기 사본"""
    import kopack
    out = {'/STRKTEXT.IDF': open(os.path.join(ROOT, 'work', 'build', 'STRKTEXT.IDF'), 'rb').read()}
    for m in ('CRIM', 'DRAC', 'BLKS', 'KHYB', 'KREM'):
        out['/SMFD/%sTEXT.IDF' % m] = open(os.path.join(ROOT, 'work', 'build', m + 'TEXT.IDF'), 'rb').read()
    # 2026-12-09 동영상 자막: 안 쓰는 디버그 글꼴 자리(실행 파일·다른 파일이 이름을 안 부름)를 자막 묶음으로
    out['/G_DBGFON.FON'] = open(os.path.join(ROOT, 'work', 'build', 'G_DBGFON.FON'), 'rb').read()
    # 2026-12-09 AF(판별 짧은 무전) 자막: 파일 꼬리(마지막 섹터 남는 자리)에 덩이 — kopack.af_subs 가 work/build/AF/ 에 만듦
    import glob as _g
    for p in sorted(_g.glob(os.path.join(ROOT, 'work', 'build', 'AF', '*.AF?'))):
        out['/AUDIO/' + os.path.basename(p)] = open(p, 'rb').read()
    exe = bytearray(open(os.path.join(ROOT, 'work', 'disc0', '0.'), 'rb').read())
    a, b = kopack.EXE_PATCH; o = a - kopack.EXE_BASE
    assert exe[o:o + 20] == bytes.fromhex('4F22D404D004400BE50FD10421024F26000B0009'), '실행 파일 적재 함수 원본 불일치'
    exe[o:o + len(b)] = b
    out['/0.'] = bytes(exe)
    for f in out: assert f in fs, f
    return out


def dir_records(fh, lba, size, base='/'):
    out = {}
    for si in range((size + 2047) // 2048):
        fh.seek((lba + si) * 2352 + 16); d = fh.read(2048); p = 0
        while p < 2048:
            L = d[p]
            if L == 0:
                break
            el, sz, fl = struct.unpack_from('<I', d, p + 2)[0], struct.unpack_from('<I', d, p + 10)[0], d[p + 25]
            nm = d[p + 33:p + 33 + d[p + 32]]
            if nm not in (bytes([0]), bytes([1])):
                name = nm.decode('ascii', 'replace').split(';')[0]
                if fl & 2:
                    out.update(dir_records(fh, el, sz, base + name + '/'))
                else:
                    out[base + name] = (lba + si, p)
            p += L
    return out


def put_sector(fh, lba, data2048, template):
    sec = bytearray(template)
    m = lba + 150; mm, ss, ff = m // 4500, (m // 75) % 60, m % 75
    bcd = lambda x: (x // 10) << 4 | (x % 10)
    sec[12:16] = bytes([bcd(mm), bcd(ss), bcd(ff), 1])
    sec[16:2064] = data2048 + bytes(2048 - len(data2048))
    fh.seek(lba * 2352); fh.write(recalc_sector(bytes(sec)))


def patch_record(fh, rec, lba, size):
    rs, ro = rec
    fh.seek(rs * 2352); sec = bytearray(fh.read(2352))
    struct.pack_into('<I', sec, 16 + ro + 2, lba); struct.pack_into('>I', sec, 16 + ro + 6, lba)
    struct.pack_into('<I', sec, 16 + ro + 10, size); struct.pack_into('>I', sec, 16 + ro + 14, size)
    fh.seek(rs * 2352); fh.write(recalc_sector(bytes(sec)))


FIXED = {'/STRKTEXT.IDF': (281168, 32), '/G_DBGFON.FON': (281200, 77)}


def plan(n):
    rom = disc.bin_path(n)
    fs = {p: (l, s) for p, l, s in disc.files(rom)}
    ch = changes(fs)
    end = os.path.getsize(rom) // 2352
    sec_of = lambda b: (b + 2047) // 2048
    movers = [f for f, data in ch.items() if len(data) > sec_of(fs[f][1]) * 2048]
    holes = sorted([fs[f][0], fs[f][0] + sec_of(fs[f][1])] for f in movers)
    # 트랙 1 끝 VIDEOS.RES 뒤 0 섹터(LBA 281127~281276, 0 확인 2026-12-09) — 트랙 길이·CDDA1 위치 유지
    last = max(l + sec_of(s) for l, s in fs.values() if l < end)
    if last < end:
        f0 = open(rom, 'rb'); z = disc.sec(f0, last, end - last); f0.close()
        assert z.count(0) == len(z), '트랙 끝 빈자리가 0 이 아님'
        holes.append([last, end])
    place = {}
    # 12-09 고정 칸(빌드마다 같은 LBA — 옛 시험본 스테이트가 빈칸 읽지 않게): STRKTEXT 281168~281199 · G_DBGFON 281200~281276
    if n == 0:
        for f, (l0, cap) in FIXED.items():
            if f in movers:
                need = sec_of(len(ch[f])); assert need <= cap, ('고정 칸 넘침', f, need, cap)
                assert all(not (l0 < h1 and h0 < l0 + cap) for p2, (h0, h1) in ((p2, (fs[p2][0], fs[p2][0] + sec_of(fs[p2][1]))) for p2 in fs) if p2 not in movers), ('고정 칸이 다른 파일과 겹침', f)
                place[f] = (l0, '고정 칸')
        movers = [f for f in movers if f not in place]
        holes = [h for h in holes if not any(h[0] < l0 + cap and l0 < h[1] for l0, cap in FIXED.values())]
    for f in sorted(movers, key=lambda f: -len(ch[f])):
        need = sec_of(len(ch[f]))
        fit = [h for h in holes if h[1] - h[0] >= need]
        if fit:
            h = min(fit, key=lambda h: h[1] - h[0]); place[f] = (h[0], '옛 자리 재사용'); h[0] += need
        else:
            place[f] = (end, '트랙 끝으로 옮김'); end += need
    return rom, fs, ch, place, end


def build(n, write, install):
    rom, fs, ch, place, end = plan(n)
    name = disc.NAMES[n]
    print('디스크 %d: 바꿀 파일 %d · 트랙 1 섹터 %d → %d (한도 %d)%s' % (n, len(ch), os.path.getsize(rom) // 2352, end, MAX_SEC, '' if end <= MAX_SEC else ' ⛔넘침'))
    for f, data in ch.items():
        lba, size = fs[f]
        how = place.get(f, (lba, '제자리'))
        print('  %-14s %9d → %9d B · %s LBA %d' % (f, size, len(data), how[1], how[0]))
    assert end <= MAX_SEC
    if not write:
        return
    od = os.path.join(OUT, name); os.makedirs(od, exist_ok=True)
    src_dir = os.path.dirname(rom)
    for x in os.listdir(src_dir):
        if 'Track 1)' not in x and os.path.isfile(os.path.join(src_dir, x)):
            shutil.copyfile(os.path.join(src_dir, x), os.path.join(od, x))
    t1 = os.path.join(od, os.path.basename(rom))
    shutil.copyfile(rom, t1)
    newpos = {}
    with open(t1, 'r+b') as fh:
        fh.seek(16 * 2352); pvd = bytearray(fh.read(2352))
        rlba, rsz = struct.unpack_from('<I', pvd, 16 + 156 + 2)[0], struct.unpack_from('<I', pvd, 16 + 156 + 10)[0]
        recs = dir_records(fh, rlba, rsz)
        fh.seek(16 * 2352); template = fh.read(2352)
        for f, data in ch.items():
            lba, size = fs[f]
            if f not in place:
                wlba = lba; pad = data + bytes(max(0, size - len(data)))
            else:
                wlba = place[f][0]; pad = data
            nsec = (len(pad) + 2047) // 2048
            for i in range(nsec):
                chunk = pad[i * 2048:(i + 1) * 2048]
                if wlba == lba:
                    fh.seek((lba + i) * 2352); sec = bytearray(fh.read(2352))
                    if sec[16:16 + len(chunk)] == chunk:
                        continue
                    sec[16:16 + len(chunk)] = chunk
                    fh.seek((lba + i) * 2352); fh.write(recalc_sector(bytes(sec)))
                else:
                    put_sector(fh, wlba + i, chunk, template)
            if wlba != lba or len(data) != size:
                patch_record(fh, recs[f], wlba, len(data))
            newpos[f] = (wlba, len(data))
        vol = struct.unpack_from('<I', pvd, 16 + 80)[0]
        if end > vol:
            struct.pack_into('<I', pvd, 16 + 80, end); struct.pack_into('>I', pvd, 16 + 84, end)
            fh.seek(16 * 2352); fh.write(recalc_sector(bytes(pvd)))
    fs2 = {p: (l, s) for p, l, s in disc.files(t1)}
    with open(t1, 'rb') as fh:
        for f, data in ch.items():
            l, s = fs2[f]
            assert (l, s) == newpos[f] and disc.sec(fh, l, (s + 2047) // 2048)[:s] == data, f
    m = md5(t1)
    print('  ✅트랙 1 md5 %s · 섹터 %d → %s' % (m, os.path.getsize(t1) // 2352, t1))
    if install:
        dst = os.path.join(F_DIR, name, os.path.basename(rom))
        shutil.copyfile(t1, dst)
        print('  F: 설치', '✅' if md5(dst) == m else '⛔ md5 불일치', dst)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    discs = [0]
    if '--disc' in sys.argv:
        discs = [int(x) for x in sys.argv[sys.argv.index('--disc') + 1].split(',')]
    for n in discs:
        build(n, '--write' in sys.argv, '--install' in sys.argv)


if __name__ == '__main__':
    main()
