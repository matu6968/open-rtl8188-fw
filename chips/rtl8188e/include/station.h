#ifndef RTL8188E_STATION_H
#define RTL8188E_STATION_H

#define P2P_FLAGS 0x8141u
#define P2P_BEACON_RECEIVED 0x8142u
#define P2P_BEACON_TIMER_FIRED 0x8143u
#define P2P_STATE 0x8144u
#define STATION_TX_STATE 0x8145u
#define STATION_POWER_MODE 0x814bu

#define P2P_ENABLE 0x01u
#define P2P_OWNER 0x02u
#define P2P_DISCOVERY 0x40u

void update_active_macid(unsigned char macid, unsigned char active) __reentrant;
/* Keep these two-byte arguments in DPTR on the 8051. */
void set_station_timing_value(unsigned int index_value);
#define set_station_timing(index, value) \
    set_station_timing_value(((unsigned int)(index) << 8) | (unsigned char)(value))
void apply_media_status(const volatile __xdata unsigned char *parameters);
void reset_station_mac(void);
void program_radio_register(unsigned int path_register);
unsigned char drain_station_tx_queues(void);
unsigned char tx_queues_empty(void);
void quiesce_station_mac(void);
void set_transmit_pause(unsigned int phase_mask);
void send_station_power_template(unsigned char mode);
void send_station_pspoll(void);
void send_station_qos_null(void);
void enable_fw_irq_mask(unsigned int index_mask);
#define enable_fw_irq_bits(index, mask) \
    enable_fw_irq_mask(((unsigned int)(index) << 8) | (unsigned char)(mask))
void request_station_transition(unsigned int target_option);
void enter_station_state_eight(void);
void resume_station_state_twelve(void);
void service_deferred_transition(void);

#endif
