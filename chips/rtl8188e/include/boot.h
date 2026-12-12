#ifndef RTL8188E_BOOT_H
#define RTL8188E_BOOT_H

extern const __code unsigned char fw_init_records[];
void apply_init_table(const __code unsigned char *records) __reentrant;
void prepare_firmware_boot(void);
void initialize_controller(void);
void initialize_station_defaults(void);
void publish_firmware_ready(void);
void finish_firmware_startup(void);

#endif
