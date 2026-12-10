/* Absolute-address accessors for the 8051 memory spaces. Upper internal RAM
 * is only reachable with @Ri, so IDATA() must be used for it.
 */
#ifndef MCS51_ACCESS_H
#define MCS51_ACCESS_H

#include <mcs51/8051.h>

#define XDATA(addr) (*(volatile __xdata unsigned char *)(unsigned int)(addr))
#define PDATA(addr) (*(volatile __pdata unsigned char *)(unsigned char)(addr))
#define IDATA(addr) (*(volatile __idata unsigned char *)(unsigned char)(addr))

/* Name a byte of lower internal RAM (below 0x80) at a fixed address. The
 * compiler addresses it directly, in fewer bytes than IDATA() needs, and
 * allocates nothing. From 0x80 up a direct access reaches an SFR: use IDATA().
 */
#define DATA_AT(name, address) \
    static __data __at (address) volatile unsigned char name

#endif
