/* Wake-on-WLAN code that is not linked into a shipped image. */
#ifndef RTL8188F_WOWLAN_H
#define RTL8188F_WOWLAN_H

void decode_wowlan_remote_wake(void);
void configure_wowlan_offload_pages(void);
void configure_wowlan_rx_filter(void);
void report_wowlan_rx_match(unsigned char status);
void configure_usb_wake_signal(unsigned char request);
void signal_wowlan_rx_wake(void);

#endif
