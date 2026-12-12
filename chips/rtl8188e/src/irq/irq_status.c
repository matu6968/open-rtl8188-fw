#include "mcs51_access.h"
#include "mailboxes.h"
#include "regs.h"
#include "rom.h"
#include "runtime.h"
#include "station.h"

__sfr __at (0x91) MCU_INTERRUPT_STATUS;

/* Preserve the order: sample all four status bytes before acknowledging any. */
static void snapshot_interrupts(unsigned int status, unsigned char mask_address) __reentrant
{
    unsigned char i;
    unsigned char pending_address = mask_address + 4;

    for (i = 0; i < 4; ++i)
        IDATA(pending_address + i) = XDATA(status + i) & IDATA(mask_address + i);
    for (i = 0; i < 4; ++i)
        XDATA(status + i) = IDATA(pending_address + i);
}

/* Stock 0x7511 and 0x753e. The dispatchers consume the pending bytes in IDATA. */
void snapshot_firmware_interrupts(void)
{
    snapshot_interrupts(REG_FWISR, 0x3d);
}

void snapshot_extended_interrupts(void)
{
    snapshot_interrupts(REG_FTISR, 0x45);
    MCU_INTERRUPT_STATUS &= 0xdf;
}

/* Stock 0x46be. Dispatch the primary flags in controller order. */
void dispatch_firmware_interrupt(void)
{
    XDATA(REG_FW_TRACE) = 0xbe;
    XDATA(REG_FW_TRACE + 1) = 0x46;
    snapshot_firmware_interrupts();
    if (IDATA(0x41) & 0x10)
        handle_host_mailbox_interrupt();
    if ((IDATA(0x41) & 0x40) && (XDATA(P2P_FLAGS) & P2P_ENABLE)) {
        XDATA(P2P_BEACON_RECEIVED) = 0;
        XDATA(P2P_BEACON_TIMER_FIRED) = 0;
    }
    if (IDATA(0x43) & 1)
        handle_beacon_receive_interrupt();
    if (IDATA(0x43) & 2)
        handle_beacon_timer_interrupt();
    if (IDATA(0x43) & 4)
        handle_beacon_timing_interrupt();
    if (IDATA(0x43) & 8)
        handle_beacon_timeout_interrupt();
    if (IDATA(0x43) & 0x10)
        handle_beacon_timeout_clear();
    if (IDATA(0x43) & 0x20)
        handle_beacon_power_interrupt();
    if (IDATA(0x43) & 0x40)
        handle_beacon_power_release();
    if (IDATA(0x44) & 2)
        handle_tx_queue_power_interrupt();
    XDATA(REG_FW_TRACE) = 0xbf;
    XDATA(REG_FW_TRACE + 1) = 0x46;
}

/* Stock 0x76e7. Complete the first port's pending TSF reset. */
static void complete_tsf_reset(void)
{
    if (XDATA(0x81bc)) {
        XDATA(0x81bc) = 0;
        XDATA(REG_DUAL_TSF_RST) |= 1;
        ++XDATA(REG_FW_RESET_TSF_CNT_0);
    }
}

/* Stock 0x47f6. Dispatch the extended flags in controller order. */
void dispatch_extended_interrupt(void)
{
    XDATA(REG_FW_TRACE) = 0xf6;
    XDATA(REG_FW_TRACE + 1) = 0x47;
    snapshot_extended_interrupts();
    if (IDATA(0x49) & 2)
        handle_beacon_watchdog_interrupt();
    if (IDATA(0x49) & 4)
        handle_beacon_window_interrupt();
    if (IDATA(0x4a) & 1)
        handle_host_power_interrupt();
    if (IDATA(0x4a) & 0x10)
        complete_tsf_reset();
    if (IDATA(0x4b) & 2)
        handle_p2p_window_end();
    if (IDATA(0x4b) & 1)
        handle_p2p_window_start();
    /* IDATA 0x4b bit 4 calls a single RET at 0x4ff1. */
    if (IDATA(0x4c) & 2)
        queue_host_work(HOST_WORK_C2H);
    if (IDATA(0x4c) & 0x10)
        handle_template_timer_interrupt();
    if (IDATA(0x4c) & 0x20)
        handle_state_six_completion();
    if (IDATA(0x4c) & 0x40)
        handle_state_fourteen_completion();
    XDATA(REG_FW_TRACE) = 0xf7;
    XDATA(REG_FW_TRACE + 1) = 0x47;
}

/* Stock 0x4684. The page-zero status registers use the serialized ROM write. */
static void snapshot_system_interrupts(void)
{
    unsigned char i;

    for (i = 0; i < 4; ++i)
        IDATA(0x39 + i) = XDATA(0x54u + i) & IDATA(0x35 + i);
    for (i = 0; i < 4; ++i)
        rom_write_xdata_page_zero((0x54u + i) << 8 | IDATA(0x39 + i));
    MCU_INTERRUPT_STATUS &= 0xef;
}

/* Stock 0x4635 and ROM-routed slot 0x4043. */
void dispatch_system_interrupt(void)
{
    XDATA(REG_FW_TRACE) = 0x35;
    XDATA(REG_FW_TRACE + 1) = 0x46;
    snapshot_system_interrupts();
    XDATA(REG_FW_TRACE) = 0x36;
    XDATA(REG_FW_TRACE + 1) = 0x46;
}
