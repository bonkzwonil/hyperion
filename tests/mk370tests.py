#!/usr/bin/env python3
"""Generate hfplong370.tst and ex370.tst (System/370, no assembler needed).

  mk370tests.py HERCULES-PREFIX     the expected values are what THAT Hercules computes:
                                    use an unmodified build, then test the changed one.
"""
import os, re, subprocess, sys, tempfile

def rr(op, a, b=0): return '%02X%X%X' % (op, a, b)
def rx(op, r, d, x=0, b=0): return '%02X%X%X%X%03X' % (op, r, x, b, d)
def si(op, d, b, i): return '%02X%02X%X%03X' % (op, i, b, d)
def ss(op, l, d1, b1, d2, b2): return '%02X%02X%X%03X%X%03X' % (op, l - 1, b1, d1, b2, d2)
LD, STD, L, ST, LA, STC, MVC, LM = 0x68, 0x60, 0x58, 0x50, 0x41, 0x42, 0xD2, 0x98

class Code:
    """code from org on, with labels; 'items' may contain functions of the label table"""
    def __init__(self, org): self.org, self.pc, self.items, self.lab = org, org, [], {}
    def label(self, n): self.lab[n] = self.pc
    def __call__(self, h, n=None):
        self.items.append((self.pc, h)); self.pc += n or len(h) // 2
    def lines(self):
        o = [(a, h(self.lab) if callable(h) else h) for a, h in self.items]
        return ['r %X=%s' % x for x in o]

def table(addr, hexes): return ['r %X=%s' % (addr + i * len(h) // 2, h) for i, h in enumerate(hexes)]

HEAD = ['sysreset', 'mainsize    2', 'numcpu      1', 'sysclear', 'archlvl     370', 'cr 0=00000000',
        'FACILITY DISABLE HERC_370_EXTENSION', 'r 0=0000000000000200', 'r 68=0000000000000A00', 'r 80=7FFFFFFF']

def hfp():
    """AD SD MD DD and the RR forms over pairs of operands, with program mask 0 and 3"""
    n = '4110000000000000 C110000000000000 41FFFFFFFFFFFFFF 40FFFFFFFFFFFFFF 4210000000000001 C1123456789ABCDE'.split()
    pairs = [(a, b) for a in n for b in n[:4]]
    pairs += [tuple(p.split()) for p in '''
        0000000000000000 0000000000000000/8000000000000000 0000000000000000/0000000000000000 C110000000000000
        4100000000000000 4200000000000000/4100000000000001 C100000000000001/4100123456789ABC 4200000000000123
        7FFFFFFFFFFFFFFF 7FFFFFFFFFFFFFFF/7F80000000000000 7F80000000000000/7F10000000000000 FF0FFFFFFFFFFFFF
        0010000000000000 8010000000000001/0110000000000000 01FFFFFFFFFFFFFF/0010000000000000 0010000000000000
        4E10000000000000 4110000000000000/4F10000000000000 C110000000000000/5010000000000000 C110000000000000
        5F10000000000000 411FFFFFFFFFFFFF/4110000000000000 4E1FFFFFFFFFFFFF/411000000000000F C0FFFFFFFFFFFFF1
        2010000000000000 2010000000000000/6080000000000000 6080000000000000/7010000000000000 2010000000000000
        4080000000000000 4120000000000000/C3A5A5A5A5A5A5A5 425A5A5A5A5A5A5A/4110000000000000 0000000000000000'''.replace('\n', '/').split('/') if p.strip()]
    ops = [rx(o, 0, 8, 0, 1) for o in (0x6A, 0x6B, 0x6C, 0x6D)] + [rr(o, 0, 2) + '0700' for o in (0x2A, 0x2B, 0x2C, 0x2D)]
    RES = 0x4000; size = 16 * len(pairs) * len(ops) * 2
    c = Code(0x200)
    c(lambda l: rx(L, 3, l['res']), 4); c(rx(LA, 6, 2)); c(rr(0x1B, 7, 7))
    c.label('mask'); c(rx(LA, 4, 0x400)); c(rx(LA, 5, len(ops)))
    c.label('op'); c(lambda l: ss(MVC, 4, l['opi'], 0, 0, 4), 6)
    c(lambda l: rx(L, 1, l['pairs']), 4); c(rx(LA, 2, len(pairs)))
    c.label('loop'); c(rx(LD, 0, 0, 0, 1)); c(rx(LD, 2, 8, 0, 1)); c(rr(0x04, 7))
    c.label('opi'); c('00000000'); c(rr(0x05, 8, 0)); c(rx(STD, 0, 0, 0, 3))
    c(rx(0x88, 8, 24)); c(rx(STC, 8, 8, 0, 3)); c(rx(LA, 3, 16, 0, 3)); c(rx(LA, 1, 16, 0, 1))
    c(lambda l: rx(0x46, 2, l['loop']), 4); c(rx(LA, 4, 4, 0, 4)); c(lambda l: rx(0x46, 5, l['op']), 4)
    c(lambda l: rx(L, 7, l['m3']), 4); c(lambda l: rx(0x46, 6, l['mask']), 4); c('820003F0')
    c(c.pc % 4 and '0700' or '07000700'); c.label('res'); c('%08X' % RES); c.label('pairs'); c('00001000'); c.label('m3'); c('03000000')
    h = [ss(MVC, 2, 10, 3, 0x2A, 0), '82000028']
    body = c.lines() + ['r A00=' + ''.join(h), 'r 3F0=000A000000000000'] + table(0x400, ops) + table(0x1000, [a + b for a, b in pairs])
    return ('hfplong370: AD SD MD DD ADR SDR MDR DDR, normal and rare operands',
            '16 bytes per case: result, condition code byte, interruption code', body, RES, size, '1.0')

def ex():
    """EX: OR of the 2nd byte, page crossing target, branches, program checks, changed target; NI OI XI"""
    R = 0x4000; c = Code(0x200)
    def save(r, o): c(rx(ST, r, o, 0, 9))
    def cc(o): c(rr(0x05, 8, 0)); c(rx(0x88, 8, 24)); c(rx(STC, 8, o, 0, 9))
    c(lambda l: rx(L, 9, l['res']), 4); c(lambda l: rx(L, 11, l['pg']), 4); c(rx(LA, 10, 0x400, 0, 9))
    c(rx(LA, 1, 0x107)); c(rx(LA, 2, 0xF0))                     # low bytes 07 and F0
    c(rx(0x44, 0, 0x600)); c(rx(0x44, 1, 0x606))                 # MVC, length 1 / 8 by OR
    c(rx(0x44, 1, 0x7FE, 0, 11))                                 # MVC crossing a 2K page
    c(rx(0x44, 1, 0xFFE, 0, 11))                                 # ... and a 4K page
    c(rx(0x44, 2, 0x60C)); cc(0x100)                             # TM with mask from R2
    c(rx(0x44, 2, 0x610)); cc(0x101); c(rx(0x44, 2, 0x614)); cc(0x102); c(rx(0x44, 2, 0x618)); cc(0x103)
    for k, (op, i) in enumerate(((0x94, 0x0F), (0x94, 0), (0x96, 0), (0x96, 0x81), (0x97, 0x81), (0x97, 0x18))):
        c(si(op, 0x60, 9, i)); cc(0x110 + 2 * k); c(ss(MVC, 1, 0x111 + 2 * k, 9, 0x60, 9))
    c(rx(0x44, 0, 0x620)); c.label('bal'); c('0700'); save(5, 0x120)     # BAL under EX: link address
    c(rx(0x44, 2, 0x624)); c(rx(LA, 6, 0xBAD)); c.label('br'); save(6, 0x124)  # BC mask from R2, taken
    c(rx(0x44, 0, 0x624)); c(rx(LA, 6, 0x123)); save(6, 0x128)           # BC mask 0, not taken
    c(rx(0x44, 0, 0x628)); c(rx(0x44, 0, 0x601)); c(rx(0x44, 0, 0x62C))  # EX of EX, odd target, bad opcode
    c(rx(LA, 7, 0x777)); c(rx(0x44, 1, 0x630))                                        # LR 0,x by OR: R0 = R7
    save(0, 0x12C)
    c(rx(LA, 7, 5)); c.label('smc'); c(rx(STC, 7, 0x635)); c(rx(0x44, 0, 0x634))  # change target, then EX
    save(0, 0x130); c(lambda l: rx(0x46, 7, l['smc']), 4); c('820003F0')
    c(c.pc % 4 and '0700' or '07000700'); c.label('res'); c('%08X' % R); c.label('pg'); c('00005000')
    l = c.lab
    assert c.pc <= 0x3F0
    body = c.lines() + ['r A00=' + ss(MVC, 8, 0, 10, 0x28, 0) + rx(LA, 10, 8, 0, 10) + '82000028', 'r 3F0=000A000000000000',
        'r 500=C1C2C3C4C5C6C7C8', 'r 600=' + ss(MVC, 1, 0, 9, 0x500, 0), 'r 606=' + ss(MVC, 1, 0x10, 9, 0x500, 0),
        'r 57FE=' + ss(MVC, 1, 0x20, 9, 0x500, 0), 'r 5FFE=' + ss(MVC, 1, 0x30, 9, 0x500, 0),
        'r 60C=' + si(0x91, 0x500, 0, 0), 'r 610=' + si(0x94, 0x40, 9, 1), 'r 614=' + si(0x96, 0x41, 9, 1), 'r 618=' + si(0x97, 0x42, 9, 1),
        'r 4040=5AA5FF', 'r 4060=3C', 'r 620=' + rx(0x45, 5, l['bal']), 'r 624=' + rx(0x47, 0, l['br']), 'r 628=' + rx(0x44, 0, 0x600),
        'r 62C=00000000', 'r 630=1800', 'r 634=1830']
    return 'ex370: EXECUTE edge cases, NI OI XI', '', body, R, 0x420, '0.1'

def make(name, spec, herc):
    title, note, body, res, size, t = spec
    # program checks are part of the test and end up in the result area: do not log them
    run = HEAD + body + ['pgmtrace -%X' % i for i in range(1, 16)] + ['runtest     ' + t]
    show = ['r %X.20' % a for a in range(res, res + size, 32)]
    with tempfile.TemporaryDirectory() as d:
        open(d + '/t.cnf', 'w').write('0009 3215-C /\n'); open(d + '/t.rc', 'w').write('\n'.join(run + show + ['exit']) + '\n')
        e = dict(os.environ, LD_LIBRARY_PATH=f'{herc}/lib:{herc}/lib/hercules')
        out = subprocess.run([herc + '/bin/hercules', '-d', '-t2.0', '-p', herc + '/lib/hercules', '-f', 't.cnf', '-r', 't.rc'], cwd=d, env=e,
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace').stdout
    mem = {int(m[1], 16): m[2] for m in re.finditer(r'HHC02290I R:([0-9A-F]+)  ((?:[0-9A-F]{8} ?){4})', out)}
    lines = [f'*Testcase {title}', '* Generated by mk370tests.py; expected values computed by Hercules 4.x before the', '* fast paths of TWEAKING.md.' + (' ' + note + '.' if note else '')] + run
    for a in range(res, res + size, 32):
        lines += ['*Compare', 'r %X.10' % a, '*Want ' + mem[a].strip(), '*Compare', 'r %X.10' % (a + 16), '*Want ' + mem[a + 16].strip()]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + '.tst')
    open(path, 'w').write('\n'.join(lines + ['*Done', '']))
    return out, mem

if __name__ == '__main__':
    for name, spec in (('hfplong370', hfp()), ('ex370', ex())):
        out, mem = make(name, spec, os.path.abspath(sys.argv[1]))
        bad = [l for l in out.split('\n') if re.search(r'HHC\d+[ES]|HHC00809|HHC02332|HHC02336|HHC02337|HHC02339|HHC00801', l)]
        print(name, len(mem), 'rows', *bad[:12], sep='\n  ')
