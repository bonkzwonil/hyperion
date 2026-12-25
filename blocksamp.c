/* BLOCKSAMP.C  Statistical profiler for guest code blocks           */
/*                                                                   */
/* Loadable module, needs no change in the emulator. A thread reads  */
/* the instruction pointer of every running CPU about every 50 us    */
/* and decodes forward to the next branch: the end of a block is     */
/* unambiguous, its start is not. Counts are kept per block end.     */
/*                                                                   */
/*   BLOCKSAMP_CTL=/path hercules ...     ldmod blocksamp            */
/*                                                                   */
/* Write a file name into /path (create it under another name, then  */
/* rename): the table is written there, cleared, and /path removed.  */
/* S/370 only. Evaluate with jit/blocks.py, format: struct entry.    */

#include "hstdinc.h"
#include "hercules.h"
#include <sys/prctl.h>

#define SLOTS   (1 << 17)
#define NOFF    128                     /* halfwords before the end  */
#define NCODE   256

struct entry
{
    U32 end;                            /* absolute addr. behind it  */
    U32 count;                          /* samples                   */
    U32 prob;                           /* ... in problem state      */
    U32 kind;                           /* 1 branch, 2 page end      */
    U64 first, last;                    /* time of samples (us)      */
    U32 off[ NOFF ];                    /* samples by (end - ip) / 2 */
    BYTE code[ NCODE ];                 /* code up to the end        */
};

static struct entry* tab;
static struct { U64 magic, polls, busy, waiting, odd, lost, us, instcount; } hd;
static volatile int stop;
static TID tid;

static U64 now_us( void )
{
    struct timespec t;
    clock_gettime( CLOCK_MONOTONIC, &t );
    return t.tv_sec * 1000000ULL + t.tv_nsec / 1000;
}

static U64 all_instcount( void )
{
    U64 n = 0;
    int i;
    for (i=0; i < sysblk.maxcpu; i++)
        if (IS_CPU_ONLINE( i ))
            n += INSTCOUNT( sysblk.regs[ i ]);
    return n;
}

/* Does the instruction end a block? */
static int ends_block( const BYTE* p )
{
    switch (p[0])
    {
    case 0x07: case 0x47:               /* BCR BC: not if a NOP      */
        return (p[1] & 0xF0) && (p[0] == 0x47 || (p[1] & 0x0F));
    case 0x05: case 0x06: case 0x0D:    /* BALR BCTR BASR            */
        return (p[1] & 0x0F) != 0;
    case 0x45: case 0x46: case 0x4D:    /* BAL BCT BAS               */
    case 0x86: case 0x87:               /* BXH BXLE                  */
    case 0x0A: case 0x82:               /* SVC LPSW                  */
        return 1;
    }
    return 0;
}

static void sample( REGS* regs, U64 t )
{
    BYTE *ip = regs->ip, *p, *page_end;
    struct entry* e;
    U32 end, sig, h, n;

    if (ip < sysblk.mainstor || ip >= sysblk.mainstor + sysblk.mainsize || ((uintptr_t) ip & 1))
    {
        hd.odd++;
        return;
    }
    page_end = sysblk.mainstor + (((ip - sysblk.mainstor) | 0x7FF) + 1);
    for (p = ip; p < page_end; p += ILC( p[0] ))
        if (ends_block( p ))
            break;
    n = p < page_end;
    if (n)
        p += ILC( p[0] );
    end = (U32)(p - sysblk.mainstor);
    if (end < NCODE || end > sysblk.mainsize)
    {
        hd.odd++;
        return;
    }
    /* A page frame may be reused: the last bytes belong to the key  */
    memcpy( &sig, p - 4, 4 );
    h = ((end * 2654435761U) ^ (sig * 40503U)) >> 7;
    for (int i=0; i < 64; i++)
    {
        e = &tab[ (h + i) & (SLOTS - 1) ];
        if (!e->count)
        {
            e->end = end;
            e->kind = n ? 1 : 2;
            e->first = t;
            memcpy( e->code, p - NCODE, NCODE );
        }
        else if (e->end != end || memcmp( e->code + NCODE - 4, &sig, 4 ))
            continue;
        e->count++;
        e->prob += PROBSTATE( &regs->psw ) ? 1 : 0;
        e->last = t;
        n = (U32)(p - ip) / 2;
        e->off[ n < NOFF ? n : NOFF - 1 ]++;
        return;
    }
    hd.lost++;
}

static void dump( const char* ctl )
{
    char name[ 1024 ] = "";
    FILE* f = fopen( ctl, "r" );
    U64 t = now_us(), n = all_instcount();

    if (!f)
        return;
    if (fgets( name, sizeof( name ), f ))
        name[ strcspn( name, "\n" )] = 0;
    fclose( f );
    hd.us = t - hd.us;
    hd.instcount = n - hd.instcount;
    if ((f = fopen( name, "wb" )))
    {
        fwrite( &hd, sizeof( hd ), 1, f );
        for (int i=0; i < SLOTS; i++)
            if (tab[i].count)
                fwrite( &tab[i], sizeof( tab[i] ), 1, f );
        fclose( f );
    }
    memset( tab, 0, SLOTS * sizeof( *tab ));
    memset( &hd, 0, sizeof( hd ));
    hd.magic = 0x31504D4153424C42ULL;
    hd.us = now_us();
    hd.instcount = all_instcount();
    unlink( ctl );                      /* tells the caller: done    */
}

static void* sampler( void* arg )
{
    const char* ctl = getenv( "BLOCKSAMP_CTL" );
    struct timespec pause = { 0, 45000 };
    UNREFERENCED( arg );

    prctl( PR_SET_TIMERSLACK, 1000 );
    hd.magic = 0x31504D4153424C42ULL;   /* "BLKSAMP1", roughly       */
    hd.us = now_us();
    hd.instcount = all_instcount();
    while (!stop)
    {
        U64 t = now_us();
        for (int i=0; i < sysblk.maxcpu; i++)
        {
            REGS* regs = sysblk.regs[ i ];
            if (!regs || !IS_CPU_ONLINE( i ) || regs->cpustate != CPUSTATE_STARTED)
                continue;
            if ((sysblk.waiting_mask & CPU_BIT( i )) || WAITSTATE( &regs->psw ))
                hd.waiting++;
            else
            {
                hd.busy++;
                sample( regs, t );
            }
        }
        if (!(++hd.polls & 1023) && ctl && !access( ctl, R_OK ))
            dump( ctl );
        nanosleep( &pause, NULL );
    }
    return NULL;
}

HDL_DEPENDENCY_SECTION;
{
    HDL_DEPENDENCY( HERCULES );
    HDL_DEPENDENCY( SYSBLK );
    HDL_DEPENDENCY( REGS );
}
END_DEPENDENCY_SECTION

HDL_REGISTER_SECTION;
{
    UNREFERENCED( regsym );
    if (!tab && (tab = calloc( SLOTS, sizeof( *tab ))))
        create_thread( &tid, JOINABLE, sampler, NULL, "blocksamp" );
}
END_REGISTER_SECTION

HDL_FINAL_SECTION;
{
    stop = 1;
    join_thread( tid, NULL );
}
END_FINAL_SECTION
