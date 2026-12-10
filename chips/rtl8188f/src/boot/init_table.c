#include "mcs51_access.h"

#include "boot.h"

/* CODE 0x8800, terminated by a zero opcode. */
const __code unsigned char fw_init_records[] = {
    0x41, 0x95, 0x11, 0x00,
    0x41, 0x95, 0x12, 0x00,
    0x41, 0x95, 0x19, 0x00,
    0x00,
};

/* CODE 0x87bb. Each record has a two-bit address-space selector followed
 * by the count. An extended count encodes the first chunk length and the
 * number of additional 256-byte chunks used by the 16-bit XDATA form.
 */
void apply_init_table(const __code unsigned char *records) __reentrant
{
    for (;;) {
        unsigned char opcode = *records++;
        unsigned char count = opcode & 0x1f;
        unsigned char chunks = 1;

        if (opcode == 0)
            return;
        if (opcode & 0x20) {
            chunks = count;
            count = *records++;
            if (count != 0)
                ++chunks;
        }

        switch (opcode & 0xc0) {
        case 0x00: {
            unsigned char address = *records++;
            do {
                IDATA(address++) = *records++;
            } while (--count != 0);
            break;
        }
        case 0x40: {
            unsigned int address = (unsigned int)*records++ << 8;
            address |= *records++;
            do {
                do {
                    XDATA(address++) = *records++;
                } while (--count != 0);
            } while (--chunks != 0);
            break;
        }
        case 0x80: {
            unsigned char address = *records++;
            do {
                PDATA(address++) = *records++;
            } while (--count != 0);
            break;
        }
        case 0xc0:
            do {
                unsigned char bit = *records++;
                unsigned char address = 0x20 | ((bit & 0x7f) >> 3);
                unsigned char mask = 1u << (bit & 7);
                if (bit & 0x80)
                    IDATA(address) |= mask;
                else
                    IDATA(address) &= (unsigned char)~mask;
            } while (--count != 0);
            break;
        }
    }
}
