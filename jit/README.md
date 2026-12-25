# Is a block JIT worth it?

Measured 2026-12-25 on a disposable TK5 with `blocksamp.c`, a loadable module that samples the instruction pointers of the running CPUs
from outside about every 50 us. It costs nothing measurable. `jit/blocks.py` evaluates its tables.

| Load | ns per instruction | blocks for 90 % of the time | upper bound with a JIT |
|---|---|---|---|
| LINPACK | 8 | 15 | 2.7x |
| PRIMASM | 6 | 6 | 2.3x |
| PRIMFORH | 7 | 29 | 3.6x (1.85x measured with one block by hand) |
| COBOL compile with KICKS translator | 11 | 1,700 | 2.0x |
| VSAM (IDCAMS REPRO, PRINT) | 14 | 2,400 | 1.6x |
| Assembler | 17 | 3,900 | 1.4x |
| FORTRAN H compile | 18 | 3,300 | 1.4x |
| KICKS session (BAUCHDB) | 18 | 4,500 | 1.4x |
| JES2, 30 small jobs | 28 | 2,200 | 1.2x |
| IPL | 44 | 530 | 1.1x (3 s of it is a loop waiting for the clock) |

The bound is the smaller of two estimates, both without compile time, so real gains are lower:
- Amdahl: instructions that can be translated inline become 4 times faster (assumed; the hand-written block had 5.8).
- Per instruction: at most 5.8 ns saved (measured with that block) for 90 % of the instructions (assumed).

These numbers were taken before the I/O changes 7 and 8 in TWEAKING.md.

## What it means
- For computing loops a JIT is the only way left to a factor of 2 to 3, and a few dozen blocks are enough.
- Everyday work is spread over thousands of blocks and spends much of its time outside the interpreter (I/O, locks, interrupts). There
  finding waste in the I/O path is cheaper: two small changes made the FORTRAN compiler 37 % faster.
- The same program sits at different addresses: key translated code by content, not only by address.

## Use the sampler
    BLOCKSAMP_CTL=/tmp/ctl hercules ...          console: ldmod blocksamp
    echo /tmp/phase1.bin > /tmp/x; mv /tmp/x /tmp/ctl      write the table, start a new one
    jit/blocks.py -t 5 /tmp/phase1.bin
S/370 only. Short phases: use the column `warm`, few samples make blocks look rare.
