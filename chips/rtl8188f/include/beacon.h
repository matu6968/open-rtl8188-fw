/* Missed-beacon recovery and beacon templates. */
#ifndef RTL8188F_BEACON_H
#define RTL8188F_BEACON_H

void complete_beacon_template_tx(void);
void start_beacon_template_watchdog(void);
void service_beacon_templates(void);
void complete_beacon_template_rx(void);
void handle_beacon_template_window(void);
void service_extended_beacon(void);
void service_missed_beacon(void);

#endif
