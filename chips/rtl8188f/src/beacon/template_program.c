/* Beacon template records and TX/RX register programming. */
#include "mcs51_access.h"
#include "regs.h"
#include "xram.h"

#include "beacon.h"
#include "rom.h"
#include "station.h"
#include "template.h"

#define TEMPLATE_TX_RECORDS 0x920f
#define TEMPLATE_RX_RECORDS 0x923c

unsigned char selected_template(void)
{
    return (XDATA(TEMPLATE_RX_MODE) >> 1) & 7;
}

unsigned char tx_template_offset(unsigned char index)
{
    return index * 14u;
}

unsigned char rx_template_offset(unsigned char index)
{
    return index * 27u;
}

/* Stock 0x92f6. Each TX descriptor has three address/bit pairs. The
 * address is stored high byte first and names a hardware register.
 */
void set_tx_template_register_bits(unsigned int slot_and_operation)
{
    unsigned char slot = slot_and_operation >> 8;
    unsigned char operation = slot_and_operation;
    unsigned char interrupts_enabled = EA;
    unsigned int record = TEMPLATE_TX_RECORDS + tx_template_offset(slot);

    EA = 0;
    XDATA(0x94f9) = operation;
    XDATA(0x94fa) = slot;
    for (XDATA(0x94fb) = 0; XDATA(0x94fb) < 3; ++XDATA(0x94fb)) {
        unsigned int address = (unsigned int)XDATA(record) << 8;
        unsigned char bit_index;

        address |= XDATA(record + 1);
        XDATA(0x94fc) = XDATA(address);
        bit_index = XDATA(record + 2);
        if (bit_index < 8) {
            unsigned char mask = 1u << bit_index;
            if (operation == 2)
                XDATA(0x94fc) |= mask;
            else
                XDATA(0x94fc) &= ~mask;
        }
        XDATA(address) = XDATA(0x94fc);
        record += 3;
    }
    EA = interrupts_enabled;
}

/* Stock 0xc4d9. A completed TX template enables its register bits. */
void complete_beacon_template_tx(void)
{
    if (XDATA(TEMPLATE_TX_MODE) & 1) {
        unsigned int flags = TEMPLATE_TX_FLAGS + tx_template_offset(selected_template());
        if (XDATA(flags) & 1) {
            XDATA(flags) &= 0xfe;
            XDATA(TEMPLATE_STATE) = 5;
            set_tx_template_register_bits(TEMPLATE_AND(selected_template(), 2));
        }
    }
}

/* Stock 0xaa52 in completion mode. Take control of the transmit filter
 * only after pending transmissions have drained.
 */
void set_rx_template_filter(unsigned int slot_and_mode)
{
    unsigned char slot = slot_and_mode >> 8;
    unsigned char mode = slot_and_mode;
    unsigned char interrupts_enabled = EA;

    EA = 0;
    XDATA(0x9482) = slot;
    XDATA(0x9481) = mode;
    switch (mode) {
    case 2:
        XDATA(0x9483) = XDATA(REG_TXPAUSE);
        set_tx_pause_state(0x6f4a);
        if (drain_tx_queues()) {
            XDATA(REG_MACID_SLEEP) = 0xff;
            XDATA(REG_MACID_SLEEP + 1) = 0xff;
        } else {
            set_tx_pause_state(((unsigned int)XDATA(0x9483) << 8) | 0x46);
        }
        break;
    case 1:
        set_tx_pause_state(0);
        XDATA(REG_MACID_SLEEP) = ~XDATA(TEMPLATE_RX_RECORDS + rx_template_offset(slot));
        XDATA(REG_MACID_SLEEP + 1) = ~XDATA(TEMPLATE_RX_RECORDS + rx_template_offset(slot) + 1);
        break;
    default:
        XDATA(REG_MACID_SLEEP) = 0;
        XDATA(REG_MACID_SLEEP + 1) = 0;
        break;
    }
    EA = interrupts_enabled;
}

/* Stock 0x9936. Select a hardware slot and initialize its TX descriptor. */
static unsigned char prepare_template_descriptor(unsigned char descriptor,
                                                 unsigned char slot_type) __reentrant
{
    unsigned int base;
    unsigned char slot;

    XDATA(0x94fe) = 1;
    XDATA(0x94ff) = slot_type;
    XDATA(0x94fd) = descriptor;
    slot = rom_select_template_slot(descriptor);
    base = 0xfc00u + slot;
    XDATA(REG_MGQ_BDNY) = XDATA(0x94fd);
    XDATA(base + 0x21) |= 0x80;
    XDATA(base + 0x20) &= 0xc0;
    XDATA(base + 0x21) &= 0xc0;
    XDATA(base + 0x18) = XDATA(0x9500);
    if (!(XDATA(base + 0x12) & 2))
        XDATA(base + 0x12) = (XDATA(base + 0x12) & 1) | 2 | (slot_type << 2);
    XDATA(base + 0x11) = 0xff;
    XDATA(base + 0x29) &= 0xf7;
    return slot;
}

/* Stock 0x9592 / 0xd071. If the TX engine is running, acquire it before
 * programming the template. On a drain timeout the full pause stays set.
 */
unsigned char program_tx_template(unsigned char descriptor,
                                         unsigned char transmit,
                                         unsigned char control) __reentrant
{
    unsigned char interrupts_enabled = EA;
    unsigned char running;
    unsigned char slot;

    EA = 0;
    XDATA(0x94f2) = 0;
    XDATA(0x94f3) = descriptor;
    XDATA(0x94f4) = transmit;
    XDATA(0x94f5) = control;
    running = XDATA(REG_CPU_MGQ_INFORMATION + 1);
    if (running) {
        XDATA(0x94f8) = XDATA(REG_TXPAUSE);
        set_tx_pause_state(0xff14);
        if (!drain_tx_queues()) {
            EA = interrupts_enabled;
            return 0;
        }
    }

    XDATA(0x9500) = 3;
    slot = prepare_template_descriptor(XDATA(0x94f3), 6);
    XDATA(0x94f6) = 0;
    XDATA(0x94f7) = slot;
    XDATA(0xfc10u + XDATA(0x94f7)) = XDATA(0x94f5);
    rom_program_tx_template();
    if (running)
        set_tx_pause_state(((unsigned int)XDATA(0x94f8) << 8) | 0x15);
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
    EA = interrupts_enabled;
    return 1;
}

/* Stock 0x98ee / 0x99d4. Set the receive descriptor window after draining
 * the TX engine, then release the queues used to transfer the template.
 */
void program_rx_template(unsigned char descriptor, unsigned char window) __reentrant
{
    unsigned char interrupts_enabled = EA;
    unsigned char running;
    unsigned char drained = 1;

    EA = 0;
    XDATA(0x9481) = descriptor;
    XDATA(0x9482) = window;
    XDATA(0x9483) = 0;
    running = XDATA(REG_CPU_MGQ_INFORMATION + 1);
    if (running) {
        XDATA(0x9486) = XDATA(REG_TXPAUSE);
        set_tx_pause_state(0xff36);
        drained = drain_tx_queues();
    }
    if (drained) {
        unsigned char slot;

        XDATA(0x9500) = 0x0c;
        slot = prepare_template_descriptor(XDATA(0x9481), 0);
        XDATA(0x9484) = 0;
        XDATA(0x9485) = slot;
        rom_program_rx_template();
    }
    if (running)
        set_tx_pause_state(((unsigned int)XDATA(0x9486) << 8) | 0x37);
    set_tx_pause_state(((unsigned int)(XDATA(REG_TXPAUSE) & 0x6f) << 8) | 0x38);
    XDATA(REG_CPU_MGQ_INFORMATION + 3) = 0x20;
    EA = interrupts_enabled;
}

void start_template_timeout(unsigned char timer)
{
    XDATA(0x916e) = 0;
    XDATA(0x916f) = 3;
    rom_reload_template_timer(timer);
}
