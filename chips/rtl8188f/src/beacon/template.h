/* Records and helpers shared by the beacon template files. */
#ifndef RTL8188F_TEMPLATE_H
#define RTL8188F_TEMPLATE_H

#define TEMPLATE_TX_FLAGS 0x9215
#define TEMPLATE_RX_INTERVAL 0x9239
#define TEMPLATE_RX_MODE_RECORD 0x923a
#define TEMPLATE_RX_FLAGS 0x923e

unsigned char selected_template(void);
unsigned char tx_template_offset(unsigned char index);
unsigned char rx_template_offset(unsigned char index);
/* Two bytes passed as one argument, which keeps the callee free of static RAM. */
#define TEMPLATE_AND(slot, value) (((unsigned int)(slot) << 8) | (value))

void set_tx_template_register_bits(unsigned int slot_and_operation);
void set_rx_template_filter(unsigned int slot_and_mode);
unsigned char program_tx_template(unsigned char descriptor, unsigned char transmit, unsigned char control) __reentrant;
void program_rx_template(unsigned char descriptor, unsigned char window) __reentrant;
void start_template_timeout(unsigned char timer);
void store_template_word(unsigned int address, unsigned long value) __reentrant;
void set_template_radio_channel(unsigned char channel, unsigned char config) __reentrant;
void set_template_bandwidth(unsigned char config) __reentrant;
void reload_tx_template_timeout(void);

#endif
