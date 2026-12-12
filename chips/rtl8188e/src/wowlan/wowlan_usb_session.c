#include "mcs51_access.h"
#include "regs.h"
#include "rom.h"
#include "wowlan.h"

#define REG_USB_WAKE_CONTROL 0xfe10u
#define REG_USB_LOCAL_CONTROL 0xfd00u
#define REG_USB_LOCAL_STATUS 0xfd01u
#define REG_TX_BUFFER_PAGE 0xfd10u
#define TX_BUFFER_WINDOW 0xfc00u
#define REG_TX_KEY_INDEX 0x044cu
#define REG_REPLAY_STATUS 0x044du
#define REG_TX_IV 0x81a4u
#define WOW_INITIAL_IV 0x837du
#define WOW_REPORT_KEY_INDEX 0x83adu
#define WOW_REPORT_STATUS 0x83afu
#define WOW_REPLAY_COUNTER 0x828cu
#define WOW_DISCONNECT_FLAGS 0x83c8u
#define WOW_SESSION_BYTES 39u
#define RXDMA_RELEASE 0x04u
#define IRQ_RX_PACKET 0x08u

/* Stock 0x51f1. The direction and data bits of the upper GPIOs occupy
 * separate nibbles of the same control register.
 */
static void set_wake_gpio(unsigned char pin, unsigned char high)
{
    unsigned char mask;
    unsigned char level;
    unsigned char enabled = EA;

    EA = 0;
    if (pin < 7) {
        mask = 1u << pin;
        rom_write_xdata_page_zero(0x4700u | (XDATA(0x0047) & (unsigned char)~mask));
        rom_write_xdata_page_zero(0x4600u | (XDATA(0x0046) | mask));
        level = XDATA(0x0045);
        level = high ? level | mask : level & (unsigned char)~mask;
        rom_write_xdata_page_zero(0x4500u | level);
    } else if (pin < 12) {
        mask = 1u << (pin - 4u);
        rom_write_xdata_page_zero(0x4300u | (XDATA(0x0043) & (unsigned char)~mask));
        rom_write_xdata_page_zero(0x4300u | (XDATA(0x0043) | mask));
        level = XDATA(0x0042);
        level = high ? level | mask : level & (unsigned char)~mask;
        rom_write_xdata_page_zero(0x4200u | level);
    }
    EA = enabled;
}

static unsigned int select_tx_page(unsigned char page)
{
    XDATA(REG_TX_BUFFER_PAGE) = page >> 1;
    return TX_BUFFER_WINDOW + ((page & 1u) ? 128u : 0u);
}

/* Stock 0x6228 reads the IV from the remote-control reserved page. */
static void load_initial_iv(void)
{
    unsigned char i;
    unsigned int address = select_tx_page(XDATA(WOW_AOAC_PAGES));

    for (i = 0; i < 8; ++i)
        XDATA(WOW_INITIAL_IV + i) = XDATA(address + i);
}

/* Stock 0x7e1c, before the driver reads the retained report from the TX FIFO. */
static void publish_wake_report(void)
{
    unsigned char i;
    unsigned char page = XDATA(WOW_REPORT_PAGE);
    unsigned int address;

    for (i = 0; i < 8; ++i)
        XDATA(REG_TX_IV + i) = XDATA(WOW_INITIAL_IV + i);
    XDATA(REG_TX_KEY_INDEX) = XDATA(WOW_REPORT_KEY_INDEX);
    XDATA(REG_REPLAY_STATUS) = XDATA(WOW_REPORT_STATUS);
    if (!page)
        return;

    address = select_tx_page(page);
    for (i = 0; i < 52; ++i)
        XDATA(address + i) = XDATA(WOW_INITIAL_IV + i);
}

/* USB portion of H2C 0x80. The packet source is activated by H2C 0x81. */
void wowlan_usb_set_control(const unsigned char *parameters)
{
    unsigned char pin;
    unsigned char inactive_level = 1;
    unsigned char i;

    wowlan_set_trigger_fields(parameters);
    pin = XDATA(WOW_GPIO_PIN) & 0x7fu;
    /* No true/false expressions: SDCC would keep their temporaries in internal
     * RAM byte 0x20, which routes interrupts in the boot ROM.
     */
    if (XDATA(WOW_CONTROL) & WOW_GPIO_ACTIVE_HIGH)
        inactive_level = 0;
    set_wake_gpio(pin, inactive_level);

    if (!(XDATA(WOW_CONTROL) & WOW_ENABLE)) {
        publish_wake_report();
        XDATA(0x013f) = 4;
        XDATA(REG_USB_LOCAL_CONTROL) &= 0xefu;
        XDATA(REG_USB_WAKE_CONTROL) &= 0xfbu;
        return;
    }

    XDATA(REG_USB_WAKE_CONTROL) |= 4;
    XDATA(WOW_REPORT_KEY_INDEX) = 5;
    for (i = 0; i < 8; ++i)
        XDATA(WOW_REPLAY_COUNTER + i) = 0;
}

/* USB remote-wake transition. The caller services commands serially while
 * the receive DMA is being handed to the MCU or back to the host driver.
 */
void wowlan_usb_set_remote(const unsigned char *parameters)
{
    unsigned char i;

    wowlan_set_offload_fields(parameters);
    if (!(XDATA(WOW_REMOTE_FLAGS) & WOW_REMOTE_ENABLE)) {
        XDATA(REG_TX_REPORT_CTRL) |= 0x22u;
        XDATA(REG_FWIMR) &= (unsigned char)~IRQ_RX_PACKET;
        XDATA(REG_WOW_CONTROL) &= 0xf0u;
        XDATA(REG_RXDMA_CONTROL) &= (unsigned char)~RXDMA_RELEASE;
        for (i = 0; i < WOW_SESSION_BYTES; ++i)
            XDATA(WOW_REMOTE_FLAGS + i) = 0;
        XDATA(REG_WOW_CONTROL) |= 0x20u;
        return;
    }

    XDATA(REG_TX_REPORT_CTRL) &= 0xddu;
    if (XDATA(WOW_AOAC_PAGES))
        load_initial_iv();
    XDATA(REG_WOW_REASON) = 0;
    XDATA(REG_RCR + 1) &= 0xfeu;
    XDATA(REG_RXDMA_CONTROL) |= RXDMA_RELEASE;
    wowlan_discard_queued_rx();
    XDATA(REG_FWISR) = IRQ_RX_PACKET;
    XDATA(REG_FWIMR) |= IRQ_RX_PACKET;
    XDATA(REG_WOW_CONTROL) |= WOW_ARMED;
}

/* Stock USB host wake path at 0x5a6d and 0x5f21. The USB PHY sends the wake
 * signal after the reason register has been written by the RX classifier.
 */
void wowlan_usb_signal_wake(void)
{
    unsigned char active_level = 0;

    if (XDATA(WOW_CONTROL) & WOW_GPIO_ACTIVE_HIGH)
        active_level = 1;
    if (!(XDATA(REG_USB_LOCAL_STATUS) & 0x40u))
        XDATA(REG_USB_LOCAL_CONTROL) |= 0x10u;
    XDATA(REG_CR) = 0xffu;
    rom_delay(100);
    XDATA(REG_WOW_CONTROL) |= WOW_INFORM_HOST;
    set_wake_gpio(XDATA(WOW_GPIO_DURATION) & 0x7fu, active_level);
    XDATA(WOW_DISCONNECT_FLAGS) &= 0xfeu;
}
