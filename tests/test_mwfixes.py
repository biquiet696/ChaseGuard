#!/usr/bin/env python3
"""Checks the mwfixes patch tables in src/chaseguard.c against a real speed.exe v1.3:
every expected original byte must match the game, and after the patches are applied the
new code must decode to the instructions and jump targets described in mwfixes.
Usage: tests/test_mwfixes.py /path/to/speed.exe        (needs llvm-objdump)
License: GPL-3.0-or-later (see LICENSE)"""
import os, re, struct, subprocess, sys, tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
exe = open(sys.argv[1], 'rb').read()
nt = struct.unpack_from('<I', exe, 0x3C)[0]
base = struct.unpack_from('<I', exe, nt + 24 + 28)[0]
sections = []
so = nt + 24 + struct.unpack_from('<H', exe, nt + 20)[0]
for i in range(struct.unpack_from('<H', exe, nt + 6)[0]):
    vs, va, rs, ra = struct.unpack_from('<IIII', exe, so + 40 * i + 8)
    sections.append((base + va, max(vs, rs), ra))

def file_off(addr):
    for va, size, raw in sections:
        if va <= addr < va + size:
            return raw + addr - va
    raise ValueError(hex(addr))

failed = 0
def check(ok, what):
    global failed
    print('  %-70s %s' % (what, 'ok' if ok else 'FAIL'))
    failed += not ok

# ---- parse the tables -----------------------------------------------------------------------
src = open(os.path.join(ROOT, 'src', 'chaseguard.c')).read()
def table(name):
    body = src[src.index('k_fix_%s[] = {' % name):]
    body = body[:body.index('};')]
    body = re.sub(r'/\*.*?\*/', '', body, flags=re.S)
    rows = re.findall(r'\{\s*(0x[0-9A-Fa-f]+)u,\s*(\d+),\s*\{([^}]*)\},\s*\{([^}]*)\}\s*\}', body)
    out = []
    for a, n, o, r in rows:
        nums = lambda t: [int(x, 16) for x in t.replace(' ', '').split(',') if x]
        out.append((int(a, 16), int(n), nums(o), nums(r)))
    return out

patches = {n: table(n) for n in ('memory', 'string_to_lower', '57d105')}
print('mwfixes patch tables against', sys.argv[1])
check(exe[:2] == b'MZ' and struct.unpack_from('<I', exe, nt + 24 + 16)[0] == 0x3C4040, 'speed.exe v1.3 (entry point 0x7C4040)')
check([len(patches[n]) for n in patches] == [2, 5, 2], 'tables parsed (2 + 5 + 2 patches)')

patched = bytearray(exe)
for name, rows in patches.items():
    for addr, n, orig, repl in rows:
        off = file_off(addr)
        check(len(orig) == n and len(repl) == n, '%s %08X: %d bytes' % (name, addr, n))
        check(list(exe[off:off + n]) == orig, '%s %08X: original bytes match the game' % (name, addr))
        patched[off:off + n] = bytes(repl)

# the PreventPurecall site is a hook; its original instruction is checked here
off = file_off(0x43E005)
check(exe[off:off + 6] == bytes([0xFF, 0x92, 0x80, 0x00, 0x00, 0x00]), 'PreventPurecall 0043E005: call dword ptr [edx+80h]')
slot = struct.unpack_from('<I', exe, file_off(0x890970 + 0x80))[0]
check(slot == 0x7C5200, 'slot 0x80 of the destroyed-interface vtable 0x890970 is _purecall 0x7C5200')
off = file_off(0x43E20A)
check(exe[off:off + 2] == b'\x32\xC0', 'PreventPurecall exit 0043E20C follows "xor al, al" (return false)')

# ---- decode the patched code ----------------------------------------------------------------
with tempfile.NamedTemporaryFile(suffix='.exe', delete=False) as f:
    f.write(patched)
    tmp = f.name
def disasm(start, stop):
    out = subprocess.run(['llvm-objdump', '-d', '--no-show-raw-insn', '-M', 'intel',
                          '--start-address=%#x' % start, '--stop-address=%#x' % stop, tmp],
                         capture_output=True, text=True, check=True).stdout
    return [re.sub(r'\s+', ' ', l.split(':', 1)[1].split('<')[0]).strip()
            for l in out.splitlines() if re.match(r'^\s+[0-9a-f]+:', l)]
try:
    print('patched code:')
    check(disasm(0x464EE6, 0x464EEA) == ['xor eax, eax', 'nop', 'nop'], '00464EE6 xor eax, eax')
    check(disasm(0x464F47, 0x464F4B) == ['xor eax, eax', 'nop', 'nop'], '00464F47 xor eax, eax')
    check(disasm(0x4549BF, 0x4549C1) == ['jmp 0x4549a1'], '004549BF jmp 4549A1')
    check(disasm(0x4549A1, 0x4549A9) == ['test edi, edi', 'jne 0x4549ac', 'pop edi', 'pop esi', 'jmp 0x454962'],
          '004549A1 NULL check, pop edi/esi, jmp 454962')
    check(disasm(0x4549AC, 0x4549B0) == ['mov al, byte ptr [edi]', 'jmp 0x4549c1'], '004549AC mov al,[edi]; jmp 4549C1')
    check(disasm(0x454962, 0x45496B) == ['add esp, 0x100', 'xor eax, eax', 'ret'], '00454962 add esp,100h; xor eax,eax; ret')
    check(disasm(0x4549B0, 0x4549B8) == ['sub esp, 0x100', 'push esi', 'push edi'],
          'StringToLowerCaseKey prologue matches the exit stub (100h + esi + edi)')
    check(disasm(0x454A22, 0x454A2B) == ['xor eax, eax', 'add esp, 0x100', 'ret'],
          'the game returns the same way for an empty string (00454A22)')
    check(disasm(0x57D105, 0x57D107) == ['jmp 0x57d121'], '0057D105 jmp 57D121')
    check(disasm(0x57D121, 0x57D129) == ['test ecx, ecx', 'je 0x57d11f', 'mov edx, dword ptr [ecx]', 'jmp 0x57d107'],
          '0057D121 test ecx; je 57D11F; mov edx,[ecx]; jmp 57D107')
    check(disasm(0x57D11F, 0x57D121) == ['pop esi', 'ret'], '0057D11F is the function exit (pop esi; ret)')
finally:
    os.unlink(tmp)

print('%d failed' % failed)
sys.exit(1 if failed else 0)
