/* Boot ROM entry points, reached directly or through register-ABI bridges. */
#ifndef RTL8188F_ROM_H
#define RTL8188F_ROM_H

void rom_snapshot_and_ack_fw_interrupts(void);
void rom_snapshot_and_ack_extended_fw_interrupts(void);
void rom_snapshot_and_ack_system_interrupts(void);
void rom_collect_legacy_host_mailboxes(void);
void rom_reset_mcu_peripheral_sfrs(void);
void rom_write_xdata_page_zero(unsigned int address_and_value);
unsigned char rom_read_xdata_page_zero(unsigned char address);
void rom_process_primary_work(void);
void rom_service_host_command_queue(void);
void rom_service_secondary_queue(void);
void rom_service_special_boot(void);
void rom_delay_loop(unsigned int count);
unsigned long rom_read_indirect_register(unsigned int address);
void rom_write_indirect_register(unsigned int address);
void rom_enqueue_firmware_event(unsigned int xdata_address);
void rom_initialize_register_table(void);
void rom_acknowledge_interrupt_status(void);
void rom_clear_interrupt_masks(void);
unsigned char rom_macid_is_enabled(unsigned char macid);
void rom_set_macid_media(unsigned int macid_and_state);
void rom_reset_macid_zero_radio(void);
void rom_apply_sample_rate(unsigned long macid_rate_and_mode);
void rom_queue_macid_rate_report(unsigned char macid);
void rom_reset_work_queues(void);
void rom_initialize_macid_rate_state(void);
void rom_set_power_parameter(unsigned int parameter_and_value);
void rom_reset_beacon_tracking(unsigned char reset_limit);
void rom_update_beacon_timing(void);
void rom_reload_beacon_timeout(void);
void rom_disable_fw_interrupt_bits(unsigned int channel_and_mask);
void rom_enable_fw_interrupt_bits(unsigned int channel_and_mask);
void rom_enable_extended_interrupt_bits(unsigned int channel_and_mask);
void rom_disable_extended_interrupt_bits(unsigned int channel_and_mask);
void rom_prepare_state_8(void);
void rom_resume_state_8(void);
void rom_service_beacon_power_mode(void);
void rom_recover_beacon_power_mode(void);
unsigned char rom_read_efuse_byte(unsigned long destination_and_offset);
unsigned char rom_get_wowlan_wake_pending(void);
void rom_request_wowlan_wake(void);
void rom_trigger_wowlan_gpio(unsigned char request);
unsigned char rom_select_template_slot(unsigned char descriptor);
void rom_program_tx_template(void);
void rom_program_rx_template(void);
void rom_reload_template_timer(unsigned char timer);
unsigned long rom_read_template_radio(void);
void rom_write_template_radio(void);
void rom_handle_buffered_beacon(unsigned char buffered);
void rom_collect_host_mailboxes(void);
void rom_apply_saved_power_mode(void);
void rom_resume_state_14(void);
void rom_resume_state_6(void);
void rom_resume_state_0(unsigned char resume_transmit);
void rom_prepare_state_0(void);
void rom_prepare_state_2(void);
void rom_prepare_state_6(unsigned char option);
void rom_prepare_state_14(void);
void rom_rearm_beacon_window(void);
void rom_adjust_beacon_watchdog(void);
void rom_release_macid_sample(unsigned char macid);
/* Takes the MAC ID, maximum and rate from internal RAM 0x6e, 0x73 and 0x70. */
unsigned char rom_find_next_rate(void);
unsigned int rom_multiply_rate_weight(unsigned long weight_and_count);
void rom_apply_macid_rate(unsigned char macid);
void rom_restore_macid_rate(unsigned char macid);
void rom_publish_efuse_debug_report(void);
#define read_efuse_into(destination, offset) \
    rom_read_efuse_byte(((unsigned long)(destination) << 8) | (offset))

#endif
