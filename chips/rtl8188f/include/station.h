/* Station defaults, media status and eFuse report. */
#ifndef RTL8188F_STATION_H
#define RTL8188F_STATION_H

void report_station_efuse(unsigned char use_queue);
void set_tx_pause_state(unsigned int pause_and_state);
unsigned char drain_tx_queues(void);
void update_macid_tx_option(unsigned int macid_and_value);
void reset_media_controller(void);
void handle_media_status(void);
void reset_beacon_tracking(unsigned char reset_limit);
void initialize_station_defaults(void);
void load_station_efuse_options(void);
void handle_native_media_status(void);
unsigned char read_media_parameter(unsigned char offset);
void set_macid_tx_option(unsigned int macid_and_value);
void restore_macid_zero_controller(void);

#endif
