#!/usr/bin/env python3
"""blocks.py [-t N] FILE.bin ... - evaluate the tables written by blocksamp.c (S/370)

How concentrated is the time (blocks needed for 50/80/90/95/99 %), which part of it is in
instructions a JIT can translate inline, and a rough bound for the gain:
  1 / (1 - f + f / G)   f = time in inline instructions of blocks seen >= MIN times, G = gain there
bound: only blocks seen >= MIN times in this short run; warm: all blocks, as after a long run.
codes: different block ends (last 4 instructions) wherever they are in storage. The gain G is an assumption, not a measurement: the hand-written PRIMFORH block had 5.8.
"""
import argparse, collections, pathlib, struct

HD = struct.Struct('<8Q'); E = struct.Struct('<4I2Q128I256s')
OPS = dict(l.split(':') for l in '''05:BALR 06:BCTR 07:BCR 04:SPM 08:SSK 09:ISK 0A:SVC 0D:BASR 0E:MVCL 0F:CLCL 10:LPR 11:LNR 12:LTR 13:LCR 14:NR 15:CLR 16:OR 17:XR
18:LR 19:CR 1A:AR 1B:SR 1C:MR 1D:DR 1E:ALR 1F:SLR 20:LPDR 21:LNDR 22:LTDR 23:LCDR 24:HDR 28:LDR 29:CDR 2A:ADR 2B:SDR 2C:MDR 2D:DDR 2E:AWR 2F:SWR
38:LER 39:CER 3A:AER 3B:SER 3C:MER 3D:DER 40:STH 41:LA 42:STC 43:IC 44:EX 45:BAL 46:BCT 47:BC 48:LH 49:CH 4A:AH 4B:SH 4C:MH 4D:BAS 4E:CVD 4F:CVB
50:ST 54:N 55:CL 56:O 57:X 58:L 59:C 5A:A 5B:S 5C:M 5D:D 5E:AL 5F:SL 60:STD 68:LD 69:CD 6A:AD 6B:SD 6C:MD 6D:DD 70:STE 78:LE 79:CE 7A:AE 7B:SE 7C:ME 7D:DE
80:SSM 82:LPSW 86:BXH 87:BXLE 88:SRL 89:SLL 8A:SRA 8B:SLA 8C:SRDL 8D:SLDL 8E:SRDA 8F:SLDA 90:STM 91:TM 92:MVI 94:NI 95:CLI 96:OI 97:XI 98:LM
9C:SIO 9D:TIO AC:STNSM AD:STOSM AE:SIGP B2:B2xx B6:STCTL B7:LCTL BA:CS BB:CDS BD:CLM BE:STCM BF:ICM D1:MVN D2:MVC D3:MVZ D4:NC D5:CLC D6:OC D7:XC
DC:TR DD:TRT DE:ED DF:EDMK F0:SRP F1:MVO F2:PACK F3:UNPK F8:ZAP F9:CP FA:AP FB:SP FC:MP FD:DP'''.split())
# translated inline in the first and second version of a JIT; everything else calls the old function
INLINE = set('''BALR BCTR BCR LPR LNR LTR LCR NR CLR OR XR LR CR AR SR MR ALR SLR STH LA STC IC BAL BCT BC LH CH AH SH MH ST N CL O X L C A S M AL SL
BXH BXLE SRL SLL SRA SLA SRDL SLDL STM TM MVI NI CLI OI XI LM BASR BAS CLM STCM ICM LTDR LDR STD LD ADR SDR MDR AD SD MD CD CDR'''.split())
SS = set('MVC CLC XC OC NC'.split())            # inline only for short constant lengths


def ilc(op): return 2 if op < 0x40 else 4 if op < 0xC0 else 6


def load(f):
    d = pathlib.Path(f).read_bytes()
    hd = dict(zip('magic polls busy waiting odd lost us instcount'.split(), HD.unpack_from(d)))
    return hd, [dict(end=e[0], n=e[1], prob=e[2], kind=e[3], first=e[4], last=e[5], off=e[6:134], code=e[134])
                for e in E.iter_unpack(d[HD.size:])]


def decode(b):
    """[(bytes before the end, mnemonic, raw)] from the lowest sampled address on"""
    hi = max(i for i in range(127) if b['off'][i]) if any(b['off'][:127]) else 0
    p = 256 - 2 * hi; out = []
    while p < 256:
        op = b['code'][p]; l = ilc(op)
        out.append(((256 - p) // 2, OPS.get('%02X' % op, '%02X' % op), b['code'][p:p + l])); p += l
    return out


def main():
    a = argparse.ArgumentParser(); a.add_argument('-t', type=int, default=0); a.add_argument('-m', type=int, default=20)
    a.add_argument('-g', type=float, default=4.0); a.add_argument('files', nargs='+'); a = a.parse_args()
    print(f'{"load":<9}{"busy s":>7}{"MIPS":>6}{"prob%":>6} | {"seen":>6}  blocks for 50/80/90/95/99 %       | in blocks >={a.m}: time  inline  SS     bound    warm  codes')
    for f in a.files:
        hd, bl = load(f); bl.sort(key=lambda b: -b['n']); tot = sum(b['n'] for b in bl)
        cum = 0; q = [.5, .8, .9, .95, .99]; need = []
        for i, b in enumerate(bl, 1):
            cum += b['n']
            while q and cum >= q[0] * tot: need.append(i); q.pop(0)
        code = set(); ops = collections.Counter(); hot = collections.Counter()
        for b in bl:
            ins = decode(b); prev = 'entry'; code.add(b''.join(i[2] for i in ins[-4:]))
            for o, m, raw in ins:
                # the instruction pointer is already behind the running instruction
                c = b['off'][o] if o < 127 else 0
                k = prev if not (m == 'BC' and prev == 'entry') else 'BC'
                if k in SS: k = 'SS<=16' if praw[1] < 16 else 'SS long'
                ops[k] += c
                if b['n'] >= a.m: hot[k] += c
                prev, praw = m, raw
        th = sum(b['n'] for b in bl if b['n'] >= a.m) / tot; inl = sum(v for k, v in hot.items() if k in INLINE or k == 'entry') / tot
        ss = hot['SS<=16'] / tot; fr = inl + ss
        warm = (sum(v for k, v in ops.items() if k in INLINE or k == 'entry') + ops['SS<=16']) / tot
        busy = hd['busy'] / hd['polls'] * hd['us'] / 1e6
        print(f'{pathlib.Path(f).stem:<9}{busy:7.2f}{hd["instcount"] / busy / 1e6:6.0f}{100 * sum(b["prob"] for b in bl) / tot:6.0f} | {len(bl):6d}  '
              + ' '.join(f'{n:5d}' for n in need) + f'     | {100 * th:16.0f}% {100 * inl:6.0f}% {100 * ss:4.0f}% {1 / (1 - fr + fr / a.g):7.2f}x {1 / (1 - warm + warm / a.g):6.2f}x {len(code):6d}'
              + (f'  lost {hd["lost"]} odd {hd["odd"]}' if hd['lost'] or hd['odd'] > tot / 1000 else ''))
        if a.t:
            rest = [(k, v) for k, v in ops.most_common() if k not in INLINE and k not in ('entry', 'SS<=16')][:12]
            print('   not inline:', ' '.join(f'{k} {100 * v / tot:.1f}%' for k, v in rest))
            for b in bl[:a.t]:
                print(f'   {100 * b["n"] / tot:5.1f}%  {b["end"]:06X}  ' + ' '.join(m for _, m, _ in decode(b)))


if __name__ == '__main__':
    main()
