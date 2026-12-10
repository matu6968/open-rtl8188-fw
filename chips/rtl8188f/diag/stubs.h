/* Stand-ins used only by the emulator slice. */
#ifndef RTL8188F_STUBS_H
#define RTL8188F_STUBS_H

void write_xdata_041f_20(void);
void fw_9a86(void);
void fw_9aa1(void);
unsigned char read_xdata_fc21_indexed(unsigned char index);
unsigned char fw_9ab8(unsigned int dptr);
void fw_9ac9(unsigned char r5, unsigned char r7);
unsigned char fw_9a97(void);
unsigned char fw_9e64(void);
void fw_9f41(unsigned char sum);
void fw_9b48(void);
void fw_9b3b(void);
void fw_9e5d(void);
void fw_d13b(void);
void rom_5ca3(unsigned char r7);
void rom_50d7(unsigned char r6, unsigned char r7);
void rom_273d(unsigned char r3, unsigned char r7);
void rom_6d94(unsigned char r7);
void rom_52c3(unsigned char r3, unsigned char r5, unsigned char r7);

#endif
