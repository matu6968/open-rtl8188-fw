#ifndef RTL8188E_WOWLAN_H
#define RTL8188E_WOWLAN_H

/* RTL8188EUS T-series v28 wake image state and hardware registers. */
#define WOW_WAKE_PENDING 0x8179u
#define WOW_RX_RING_LIMIT 0x80fau
#define WOW_REMOTE_FLAGS 0x816eu
#define WOW_REMOTE_OPTIONS 0x816fu
#define WOW_REMOTE_ACTION 0x8170u
#define WOW_CONTROL 0x8171u
#define WOW_GPIO_PIN 0x8172u
#define WOW_GPIO_DURATION 0x8173u
#define WOW_GPIO_PULSES 0x8174u
#define WOW_GPIO_OPTIONS 0x8175u
#define WOW_GPIO_EXTRA 0x8176u
#define WOW_PAIRWISE_CIPHER 0x83b1u
#define WOW_GROUP_CIPHER 0x83b2u
#define WOW_AOAC_PAGES 0x83b3u
#define WOW_AOAC_EXTRA_PAGES 0x83bau
#define WOW_NLO_PAGE 0x83c1u
#define WOW_REPORT_PAGE 0x83c2u
#define WOW_KEEPALIVE_FLAGS 0x83c4u
#define WOW_KEEPALIVE_INTERVAL 0x83c5u

#define REG_WOW_REASON 0x01c7u
#define REG_WOW_CONTROL 0x0690u
#define WOW_ARMED 0x02u
#define WOW_INFORM_HOST 0x01u
#define WOW_MAGIC_ENABLE 0x04u
#define WOW_UNICAST_ENABLE 0x08u
#define WOW_ENABLE 0x01u
#define WOW_GPIO_ACTIVE_HIGH 0x20u
#define WOW_REKEY_WAKE 0x40u
#define WOW_REMOTE_ENABLE 0x01u
#define WOW_PENDING 0x01u
#define WOW_RX_PATTERN 0x20u
#define WOW_RX_UNICAST 0x40u
#define WOW_RX_MAGIC 0x80u

#define WOW_REASON_PAIRWISE_KEY 0x01u
#define WOW_REASON_GROUP_KEY 0x02u
#define WOW_REASON_MAGIC 0x21u
#define WOW_REASON_UNICAST 0x22u
#define WOW_REASON_PATTERN 0x23u

void wowlan_configure_keepalive(const unsigned char *parameters);
void wowlan_set_trigger_fields(const unsigned char *parameters);
void wowlan_set_offload_fields(const unsigned char *parameters);
void wowlan_set_ciphers(const unsigned char *parameters);
void wowlan_set_aoac_pages(const unsigned char *parameters);
void wowlan_set_aoac_extra_pages(const unsigned char *parameters);
void wowlan_set_report_pages(const unsigned char *parameters);
void wowlan_set_station_pages(const unsigned char *parameters);
void wowlan_record_rx_matches(unsigned char flags);
void wowlan_discard_queued_rx(void);
void wowlan_record_key_message(unsigned int frame);
void wowlan_usb_poll_rx(void);
void wowlan_usb_set_control(const unsigned char *parameters);
void wowlan_usb_set_remote(const unsigned char *parameters);
void wowlan_usb_signal_wake(void);

#endif
