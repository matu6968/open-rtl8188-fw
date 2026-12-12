#ifndef RTL8188E_RUNTIME_H
#define RTL8188E_RUNTIME_H

unsigned char wait_for_host_work(void);
void schedule_next_task(void);
void service_idle_transition(void);
void run_init_offload(void);
void handle_host_power_interrupt(void);
void handle_state_six_completion(void);
void handle_state_fourteen_completion(void);
void apply_power_mode(const volatile __xdata unsigned char *parameters);
void update_station_interrupt_window(void);
void handle_beacon_timer_interrupt(void);
void handle_beacon_receive_interrupt(void);
void configure_beacon_template(const volatile __xdata unsigned char *parameters);
void configure_template_schedule(const volatile __xdata unsigned char *parameters);
void handle_template_timer_interrupt(void);
void handle_beacon_timeout_interrupt(void);
void handle_beacon_timeout_clear(void);
void handle_beacon_power_release(void);
void handle_beacon_power_interrupt(void);
void handle_beacon_watchdog_interrupt(void);
void handle_beacon_timing_interrupt(void);
void capture_beacon_timestamp(unsigned int destination);
void resume_beacon_receive(void);
void handle_beacon_window_interrupt(void);
void rearm_station_beacon(void);
void acknowledge_beacon_timeout(void);
void arm_beacon_timeout_inhibitor(void);
void clear_beacon_timeout_inhibitor(void);
unsigned char beacon_retry_limit_exceeded(void);
void configure_p2p_offload(const volatile __xdata unsigned char *parameters);
void reset_p2p_offload(void);
void service_p2p_media_event(void);
void handle_tx_queue_power_interrupt(void);
void handle_p2p_window_end(void);
void handle_p2p_window_start(void);

#endif
