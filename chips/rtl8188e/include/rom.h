#ifndef RTL8188E_ROM_H
#define RTL8188E_ROM_H

/* Pack an XDATA page-zero address in the high byte and its value in the low. */
void rom_write_xdata_page_zero(unsigned int address_value);
/* Pack the XDATA destination above the 16-bit fuse offset. Returns 1 on success. */
unsigned char rom_read_efuse_byte(unsigned long destination_offset);
void rom_reset_mcu_peripheral_sfrs(void);
void rom_initialize_controller_tables(void);
void rom_delay(unsigned int count);
void rom_delay_ms(unsigned int count);
void rom_init_llt(void);
unsigned char rom_read_efuse_to_tx_packet(void);
void rom_read_indirect_register(unsigned int address);
void rom_write_indirect_register(unsigned int address);
void rom_read_radio_register(unsigned int path_register);
unsigned char rom_divide_by_five(unsigned int dividend);
void rom_copy_p2p_control(unsigned int source);
/* Source in the low word and destination in the high word. */
void rom_copy_xdata(unsigned long destination_source, unsigned char length) __reentrant;
void rom_copy_patch_io_bytes(unsigned int source, unsigned char length) __reentrant;
unsigned char rom_efuse_patch_section(void);
void rom_apply_patch_16bit_phy_value(unsigned int source);
void rom_apply_patch_32bit_phy_value(unsigned int source);
void rom_apply_patch_legacy_phy_value(unsigned int value_index);
void rom_apply_patch_phy_value(unsigned int value_index);

#endif
