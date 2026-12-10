/* Reset, controller and adapter bring-up. */
#ifndef RTL8188F_BOOT_H
#define RTL8188F_BOOT_H

void initialize_interrupt_masks(void);
void initialize_controller(void);
void publish_firmware_ready(void);
unsigned char request_analog_startup(void);
void await_analog_startup(void);
void seed_startup_config_records(void);
void enable_32k_clear_debug_status(void);
void apply_init_table(const __code unsigned char *records) __reentrant;
void setup_startup_interface(void);
void clear_startup_work_state(void);
void initialize_adapter_prefix(void);
void publish_source_boot_checkpoint(void);

#endif
