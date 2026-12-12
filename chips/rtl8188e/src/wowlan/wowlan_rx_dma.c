#include "mcs51_access.h"
#include "regs.h"
#include "wowlan.h"

#define REG_RX_BUFFER_PAGE 0xfd11u
#define RX_BUFFER_WINDOW 0xfb00u
#define RX_DESCRIPTOR_SIZE 24u
#define RX_BUFFER_ALIGNMENT 128u
#define RXDMA_ADVANCE 0x01u

/* Wake v28 stores the RX FIFO boundary as a big-endian offset at 0x80fa. */
static unsigned int fifo_size(void)
{
    unsigned int last = XDATA(WOW_RX_RING_LIMIT);

    last <<= 8;
    last |= XDATA(WOW_RX_RING_LIMIT + 1);
    return last + 1;
}

static unsigned int rx_storage_length(unsigned int pointer)
{
    unsigned int base = RX_BUFFER_WINDOW + (unsigned char)pointer;
    unsigned int length;

    XDATA(REG_RX_BUFFER_PAGE) = pointer >> 8;
    length = XDATA(base + 1) & 0x3fu;
    length <<= 8;
    length |= XDATA(base);
    length += RX_DESCRIPTOR_SIZE + ((XDATA(base + 2) & 0x0fu) << 3) + (XDATA(base + 3) & 3u);
    return (length + RX_BUFFER_ALIGNMENT - 1) & ~(RX_BUFFER_ALIGNMENT - 1);
}

static void advance_rx_dma(unsigned int pointer)
{
    XDATA(REG_RXPKT_NUM) = pointer;
    XDATA(REG_RXPKT_NUM + 1) = pointer >> 8;
    XDATA(REG_RXDMA_CONTROL) |= RXDMA_ADVANCE;
}

static unsigned int fifo_read_pointer(void)
{
    unsigned int read = XDATA(REG_RXFF_READ_POINTER + 1);

    read <<= 8;
    return read | XDATA(REG_RXFF_READ_POINTER);
}

/* Stock 0x7c9f. Discard the frames that arrived before the wake filter was
 * armed. The RX DMA may add new frames while this function is running.
 */
void wowlan_discard_queued_rx(void)
{
    unsigned int read = fifo_read_pointer();
    unsigned int size = fifo_size();
    unsigned char count;

    count = XDATA(REG_RXPKT_COUNT);
    if (!(XDATA(WOW_REMOTE_FLAGS) & WOW_REMOTE_ENABLE))
        return;

    while (count--) {
        read += rx_storage_length(read);
        if (read >= size)
            read -= size;
        advance_rx_dma(read);
    }
}

/* Byte 15 of an RX descriptor reports hardware wake matches.
 * Leave the matching frame in the FIFO for the resumed driver. Wake remains
 * latched until the remote-wake disable command is processed.
 */
void wowlan_usb_poll_rx(void)
{
    unsigned int read;
    unsigned int size;
    unsigned char flags;

    if (!(XDATA(WOW_REMOTE_FLAGS) & WOW_REMOTE_ENABLE) || !XDATA(REG_RXPKT_COUNT)
            || (XDATA(WOW_WAKE_PENDING) & WOW_PENDING))
        return;

    read = fifo_read_pointer();
    XDATA(REG_RX_BUFFER_PAGE) = read >> 8;
    flags = XDATA(RX_BUFFER_WINDOW + (unsigned char)read + 15u);
    wowlan_record_rx_matches(flags);
    if (XDATA(WOW_WAKE_PENDING) & WOW_PENDING) {
        wowlan_usb_signal_wake();
        return;
    }

    size = fifo_size();
    read += rx_storage_length(read);
    if (read >= size)
        read -= size;
    advance_rx_dma(read);
}
