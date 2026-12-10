/* Host-to-controller mailbox commands. */
#ifndef RTL8188F_H2C_H
#define RTL8188F_H2C_H

void collect_host_mailboxes(void) __reentrant;
void service_h2c_queue(void);
void h2c_update_option_bit0(unsigned char value);
void h2c_store_parameter_25(unsigned char value);
void h2c_store_parameter_49(unsigned char value);
unsigned char read_saved_h2c_byte(unsigned char offset);
void write_saved_h2c_byte(unsigned int value_and_offset);
void dispatch_xdata_command_record(unsigned int address);
void signal_h2c_queue_progress(void);
void h2c_update_option_entry(void);
void h2c_store_parameter_25_entry(void);
void h2c_store_parameter_49_entry(void);
void handle_rom_rssi_command(void);

#endif
