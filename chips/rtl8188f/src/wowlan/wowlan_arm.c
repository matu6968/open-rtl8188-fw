/* Entering and leaving Wake on WLAN, and the report the driver reads after. */
#include "mcs51_access.h"
#include "regs.h"

#include "power.h"
#include "rom.h"
#include "station.h"
#include "wowlan.h"

#define TX_PAGE_WINDOW 0xfc00u
#define RXDMA_RELEASE_ENABLE 0x04
#define RX_DONE_INTERRUPT 0x08

/* The driver's remote control page. */
#define REMOTE_INFO_VALID     8   /* 0xdd */
#define REMOTE_INFO_FLAGS     9   /* 1: pairwise counter, 2: group counters */
#define REMOTE_INFO_KEY_INDEX 10
#define REMOTE_INFO_PN        16  /* pairwise, then four group counters */

/* 15.2, 0x982f. Packet counters from which the driver left off. */
static void load_packet_numbers(void)
{
    unsigned char slot = rom_select_template_slot(XDATA(REMOTE_INFO_PAGE));
    __xdata volatile unsigned char *page =
        (__xdata volatile unsigned char *)(TX_PAGE_WINDOW | slot);
    unsigned char i;

    for (i = 0; i < 8; ++i)
        XDATA(TX_PACKET_NUMBER + i) = page[i];
    if (page[REMOTE_INFO_VALID] != 0xdd)
        return;
    if (page[REMOTE_INFO_FLAGS] & 1) {
        for (i = 0; i < 8; ++i)
            XDATA(REPORT_PAIRWISE_PN + i) = page[REMOTE_INFO_PN + i];
    }
    if (page[REMOTE_INFO_FLAGS] & 2) {
        XDATA(REPORT_KEY_INDEX) = page[REMOTE_INFO_KEY_INDEX];
        for (i = 0; i < 32; ++i)
            XDATA(REPORT_GROUP_PN + i) = page[REMOTE_INFO_PN + 8 + i];
    }
}

/* 15.2, 0x98f6. Read the installed group key, which handle_group_key_frame()
 * compares to a renewed one. The driver keeps group key N in CAM entry N.
 */
static void read_group_key(void)
{
    unsigned char i;

    if (XDATA(REPORT_KEY_INDEX) >= 4)
        return;
    for (i = 0; i < 16; ++i) {
        if (!(i & 3)) {
            XDATA(0x0670) = XDATA(REPORT_KEY_INDEX) * 8 + 2 + (i >> 2);
            XDATA(0x0671) = 0;
            XDATA(0x0672) = 0;
            XDATA(0x0673) = 0x80;
            rom_delay_loop(1);
        }
        XDATA(REPORT_GROUP_KEY + i) = XDATA(0x0678 + (i & 3));
    }
}

/* 15.2, 0x9b9a. */
void start_wowlan(void)
{
    if (XDATA(REMOTE_INFO_PAGE))
        load_packet_numbers();
    read_group_key();
    XDATA(REG_WOW_WAKE_REASON) = 0;
    XDATA(RX_FIFO_LAST) = XDATA(0x0117);
    XDATA(RX_FIFO_LAST + 1) = XDATA(0x0116);
    XDATA(REG_RCR + 1) &= 0xfe;

    set_tx_pause_state(0xff35);
    quiesce_mac_for_power_save();
    XDATA(REG_RXDMA_CONTROL) |= RXDMA_RELEASE_ENABLE;
    rom_enter_wowlan();
    restore_macid_zero_controller();
    set_tx_pause_state(0);

    rom_cache_link_addresses();
    XDATA(REG_FWISR) = RX_DONE_INTERRUPT;
    rom_enable_fw_interrupt_bits(RX_DONE_INTERRUPT);
}

/* 15.2, 0x9ebb. The driver resumes encryption from the transmit counter in this
 * report, so a counter that is too low would reuse packet numbers.
 */
static void publish_wake_report(void)
{
    __xdata volatile unsigned char *page;
    unsigned char i;

    COPY_8(REPORT_TX_PN, TX_PACKET_NUMBER);
    COPY_8(REPORT_REPLAY_COUNTER, EAPOL_REPLAY_COUNTER);
    XDATA(REPORT_VERSION) = 2;
    XDATA(REPORT_CIPHER) = XDATA(GROUP_CIPHER);
    if (XDATA(WAKE_REPORT_PAGE) == 0)
        return;
    page = (__xdata volatile unsigned char *)
        (TX_PAGE_WINDOW | rom_select_template_slot(XDATA(WAKE_REPORT_PAGE)));
    for (i = 0; i < WAKE_REPORT_SIZE; ++i)
        page[i] = XDATA(WAKE_REPORT + i);
}

/* 15.2, 0x9e91. The driver sends this while reception is still armed. */
void end_wowlan_session(void)
{
    rom_write_xdata_page_zero((unsigned int)DIAGNOSTIC_FLAGS << 8);
    publish_wake_report();
    XDATA(REG_FTISR + 3) = 0x04;
    if (XDATA(HOST_INTERFACE) == INTERFACE_USB) {
        XDATA(0xfd00) &= 0xef;
        XDATA(0xfe10) &= 0xfb;
    }
}

/* 15.2, 0x9beb. Clearing the enable bit in REG_WOW_CTRL tells the driver that
 * the report is ready.
 */
void stop_wowlan(void)
{
    unsigned char i;

    rom_disable_fw_interrupt_bits(RX_DONE_INTERRUPT);
    XDATA(REG_WOW_CTRL) &= 0xd0;
    XDATA(REG_RXDMA_CONTROL) &= (unsigned char)~RXDMA_RELEASE_ENABLE;
    for (i = 0; i < 0x24; ++i)
        XDATA(WOW_OFFLOADS + i) = 0;
}
