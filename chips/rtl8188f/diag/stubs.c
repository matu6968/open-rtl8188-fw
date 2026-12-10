/* Empty stand-ins so the interrupt bodies link. They are not the firmware. */

#include "stubs.h"

void rom_5ca3(unsigned char r7) { (void)r7; }
void rom_50d7(unsigned char r6, unsigned char r7) { (void)r6; (void)r7; }
unsigned char fw_9e64(void) { return 0; }
void fw_9f41(unsigned char sum) { (void)sum; }
void fw_9b48(void) {}
void fw_9b3b(void) {}
void fw_9e5d(void) {}
void fw_d13b(void) {}
void rom_273d(unsigned char r3, unsigned char r7) { (void)r3; (void)r7; }
void rom_6d94(unsigned char r7) { (void)r7; }
void rom_52c3(unsigned char r3, unsigned char r5, unsigned char r7)
{
    (void)r3;
    (void)r5;
    (void)r7;
}
