/* Wake on WLAN. Linked only into the WoWLAN image, which the vendor driver
 * loads when the host suspends and replaces when it resumes.
 */
#ifndef RTL8188F_WOWLAN_H
#define RTL8188F_WOWLAN_H

/* State shared with the boot ROM. The ROM fixes these addresses. */
#define HOST_INTERFACE        0x84c5
#define RX_FIFO_LAST          0x85b7  /* big-endian */
#define WOW_OFFLOADS          0x8672  /* H2C 0x81, first byte */
#define WOW_OFFLOAD_OPTIONS   0x8673  /* H2C 0x81, second byte */
#define WOW_ARP_ACTION        0x8674
#define WOW_CONTROL           0x8675  /* H2C 0x80, first byte */
#define WOW_GPIO              0x8676
#define WOW_GPIO_DURATION     0x8677
#define WOW_GPIO_PULSES       0x8678
#define WOW_WAKE_PENDING      0x867a
#define WOW_BSSID             0x8681
#define WOW_IPV4_ADDRESS      0x869c
#define TX_PACKET_NUMBER      0x8742
#define EAPOL_DESCRIPTOR      0x8790
#define EAPOL_REPLAY_COUNTER  0x8795
#define EAPOL_KEY_DATA        0x87ef
#define PAIRWISE_CIPHER       0x88cc
#define GROUP_CIPHER          0x88cd
#define REMOTE_INFO_PAGE      0x88ce
#define NLO_PAGE              0x88dc
#define BEACON_WAIT_FLAG      0x88e0
#define LINK_CHECK            0x88e1  /* H2C 0x04, first byte */
#define LINK_CHECK_LIMIT      0x88e3
#define LINK_CHECK_TRIES      0x88e6
#define LINK_CHECK_BEACONS    0x88e7
#define LINK_CHECK_ANSWERED   0x88e8
#define UNWRAPPED_KEY         0x8c89

/* The wake report, in the layout of the driver's struct aoac_report. */
#define WAKE_REPORT           0x956a
#define WAKE_REPORT_SIZE      0x60
#define REPORT_TX_PN          (WAKE_REPORT + 0x00)
#define REPORT_REPLAY_COUNTER (WAKE_REPORT + 0x08)
#define REPORT_GROUP_KEY      (WAKE_REPORT + 0x10)
#define REPORT_KEY_INDEX      (WAKE_REPORT + 0x30)
#define REPORT_CIPHER         (WAKE_REPORT + 0x31)
#define REPORT_PATTERN        (WAKE_REPORT + 0x32)
#define REPORT_VERSION        (WAKE_REPORT + 0x33)
#define REPORT_REKEYED        (WAKE_REPORT + 0x34)
#define REPORT_PAIRWISE_PN    (WAKE_REPORT + 0x38)
#define REPORT_GROUP_PN       (WAKE_REPORT + 0x40)
#define WAKE_REPORT_PAGE      0x95ca

/* Receive state, in RAM nothing else uses. wowlan_entry.asm knows the first two. */
#define RX_PACKET             0x9600  /* big-endian RX FIFO offset of the descriptor */
#define RX_FRAME              0x9602  /* and of the 802.11 header */
#define RX_NEXT               0x9604
#define RX_REMAINING          0x9606
#define RX_HEADER_LENGTH      0x9607
#define RX_FRAME_TYPE         0x9608
#define RX_DECRYPTED          0x9609
#define RX_PN                 0x960a  /* eight bytes, as in the frame */
#define RX_REPLAY             0x9612  /* eight bytes */
#define RX_SENDER_MAC         0x961a  /* six bytes; wowlan_entry.asm uses these two */
#define RX_SENDER_IP          0x9620  /* four bytes */
#define RX_EAPOL              0x9624
#define RX_KEY_INDEX          0x9625

#define INTERFACE_USB  1
#define INTERFACE_SDIO 2

/* WOW_CONTROL */
#define WOW_ENABLE          0x01
#define WOW_MAGIC           0x04
#define WOW_UNICAST         0x08
#define WOW_GPIO_ACTIVE     0x20
#define WOW_WAKE_ON_REKEY   0x40
#define WOW_WAKE_ON_DEAUTH  0x80

/* WOW_OFFLOADS */
#define OFFLOAD_ENABLE 0x01
#define OFFLOAD_ARP    0x02
#define OFFLOAD_REKEY  0x08

#define LINK_CHECK_STAY_ASLEEP 0x08

#define CIPHER_NONE   0
#define CIPHER_WEP40  1
#define CIPHER_TKIP   2
#define CIPHER_CCMP   4
#define CIPHER_WEP104 5

/* Values of REG_WOW_WAKE_REASON. The driver reads those from 0xb0 up as the
 * loss of the association without a wake.
 */
#define WAKE_PAIRWISE_KEY     0x01
#define WAKE_GROUP_KEY        0x02
#define WAKE_DISASSOCIATED    0x04
#define WAKE_DEAUTHENTICATED  0x08
#define WAKE_ARP_REQUEST      0x09
#define WAKE_LINK_LOST        0x10
#define WAKE_MAGIC_PACKET     0x21
#define WAKE_UNICAST          0x22
#define WAKE_PATTERN          0x23
#define WAKE_RX_DMA_NOT_IDLE  0x42
#define WAKE_RX_DMA_RELEASED  0x43
#define ASLEEP_DISASSOCIATED   0xb2
#define ASLEEP_DEAUTHENTICATED 0xb3
#define ASLEEP_LINK_LOST       0xb5

/* Host commands. */
void handle_wowlan_control_entry(void);
void handle_remote_wake_entry(void);
void handle_wowlan_pages_entry(void);
void handle_link_check_entry(void);
void rom_h2c_keep_alive(void);
void rom_h2c_cipher_info(void);
void rom_h2c_offload_pages(void);
void rom_h2c_offload_pages_2(void);
void handle_wowlan_control(void);
void handle_remote_wake(void);
void handle_wowlan_pages(void);
void configure_link_check(void);

/* Arming and disarming. */
void start_wowlan(void);
void stop_wowlan(void);
void end_wowlan_session(void);

/* Reception. */
void handle_wowlan_receive_interrupt(void);
void service_wowlan_receive(void);
void handle_group_key_frame(void);

/* Waking the host, and losing the link. */
void set_wake_reason(unsigned char reason);
void signal_host_wake(unsigned char request);
void lose_link(unsigned char reason);
void service_wowlan_beacon(void);
void confirm_link_check(unsigned char transmit_slot);

/* Boot ROM bridges. */
unsigned char read_frame_byte(unsigned char offset);
unsigned char read_descriptor_byte(unsigned char offset);
void copy_xdata_8(unsigned long destination_and_source);
#define COPY_8(destination, source) \
    copy_xdata_8(((unsigned long)(destination) << 16) | (unsigned int)(source))
void rom_set_gpio_level(unsigned int gpio_and_level);
void rom_load_arp_template(void);
void rom_load_rekey_material(void);
void rom_enter_wowlan(void);
void rom_cache_link_addresses(void);
unsigned char rom_wait_receive_idle(void);
unsigned char rom_receive_dma_state(void);
void rom_release_received(unsigned int next_offset);
unsigned char rom_packet_may_be_released(void);
unsigned char rom_frame_is_unicast_to_us(void);
void rom_send_arp_reply(void);
void rom_unwrap_group_key(void);
void rom_install_group_key(unsigned char index);
void rom_send_group_key_reply(void);
void rom_send_null_frame(void);
void rom_check_link(void);
void rom_run_keep_alive(void);

#endif
