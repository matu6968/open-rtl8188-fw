/* Radio and host power transitions, and the beacon power interrupts. */
#ifndef RTL8188F_POWER_H
#define RTL8188F_POWER_H

void await_idle_power_request(void);
void service_idle_transition(void);
void update_media_power_state(unsigned char requested);
void apply_power_mode_parameters(void);
void handle_power_mode(void);
void quiesce_mac_for_power_save(void);
unsigned char tx_reports_are_idle(void);
void request_radio_power_transition(unsigned int state_and_option) __reentrant;
void service_deferred_power_change(void);
void update_firmware_beacon_timing(unsigned long intervals);
void handle_beacon_timer_interrupt(void);
void handle_beacon_timeout_interrupt(void);
void handle_beacon_timeout_clear_interrupt(void);
void handle_beacon_power_release_interrupt(void);
void handle_beacon_power_service_interrupt(void);
void handle_beacon_window_interrupt(void);
void handle_beacon_receive_interrupt(void);
void handle_beacon_countdown_interrupt(void);
void adjust_firmware_beacon_watchdog(void);
void handle_beacon_watchdog_interrupt(void);
void handle_beacon_notification_interrupt(void);
void handle_beacon_missed_interrupt(void);
void report_beacon_template_event(unsigned char reason) __reentrant;
void handle_beacon_template_event_interrupt(void);
void handle_beacon_power_enter_interrupt(void);
void handle_beacon_power_exit_interrupt(void);
void handle_host_power_request_interrupt(void);
void handle_state_6_completion_interrupt(void);
void handle_state_14_completion_interrupt(void);
unsigned long read_template_tsf(unsigned int address);
void handle_native_power_mode(void);
void handle_reserved_pages(void);
void handle_inactive_power(void);

#endif
