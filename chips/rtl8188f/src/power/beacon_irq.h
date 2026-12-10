/* Helpers shared by the station beacon power interrupt files. */
#ifndef RTL8188F_BEACON_IRQ_H
#define RTL8188F_BEACON_IRQ_H

void acknowledge_beacon_timeout(void);
void clear_beacon_power_inhibitors(void);
void check_media_beacon_window(void);
void update_media_beacon_state(void);
unsigned char beacon_retry_interval(void);
unsigned char count_beacon_retry(void);

#endif
