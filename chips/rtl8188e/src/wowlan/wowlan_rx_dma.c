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

/* One byte of the FIFO. A frame may wrap from the end of the ring to its start. */
static unsigned char rx_byte(unsigned int pointer)
{
    unsigned int size = fifo_size();

    if (pointer >= size)
        pointer -= size;
    XDATA(REG_RX_BUFFER_PAGE) = pointer >> 8;
    return XDATA(RX_BUFFER_WINDOW + (unsigned char)pointer);
}

/* Stock 0x59d7 and 0x5ae5. The hardware has no match flag for a key renewal, so
 * read the 802.11 frame at this FIFO offset. An EAPOL key message to this station
 * wakes the host, which must answer it: always for a pairwise key, and for a
 * group key if the driver asked. The hardware has decrypted the frame and left
 * the IV in place.
 */
void wowlan_record_key_message(unsigned int frame)
{
    unsigned char control = rx_byte(frame);
    unsigned char flags = rx_byte(frame + 1);
    unsigned char header = 24;
    unsigned char reason;
    unsigned char i;

    if (control == 0x88u) {             /* QoS data */
        header += 2;
        if (flags & 0x80u)              /* with an HT control field */
            header += 4;
    } else if (control != 0x08u) {      /* data */
        return;
    }
    if (flags & 0x40u)                  /* protected: CCMP or TKIP IV */
        header += 8;

    for (i = 0; i < 6; ++i)
        if (rx_byte(frame + 4 + i) != XDATA(REG_MACID + i))
            return;

    /* The EtherType ends the LLC header, and EAPOL follows it. */
    frame += header + 6;
    if (rx_byte(frame) != 0x88u || rx_byte(frame + 1) != 0x8eu)
        return;
    frame += 2;
    if (rx_byte(frame + 1) != 3)        /* EAPOL-Key */
        return;

    if (rx_byte(frame + 6) & 0x08u)     /* key type in the key information */
        reason = WOW_REASON_PAIRWISE_KEY;
    else if (XDATA(WOW_CONTROL) & WOW_REKEY_WAKE)
        reason = WOW_REASON_GROUP_KEY;
    else
        return;

    XDATA(WOW_WAKE_PENDING) |= WOW_PENDING;
    XDATA(REG_WOW_REASON) = reason;
}

/* Byte 15 of an RX descriptor reports hardware wake matches.
 * Leave the matching frame in the FIFO for the resumed driver. Wake remains
 * latched until the remote-wake disable command is processed.
 */
void wowlan_usb_poll_rx(void)
{
    unsigned int read;
    unsigned int size;
    unsigned int frame;
    unsigned char flags;

    if (!(XDATA(WOW_REMOTE_FLAGS) & WOW_REMOTE_ENABLE) || !XDATA(REG_RXPKT_COUNT)
            || (XDATA(WOW_WAKE_PENDING) & WOW_PENDING))
        return;

    read = fifo_read_pointer();
    XDATA(REG_RX_BUFFER_PAGE) = read >> 8;
    flags = XDATA(RX_BUFFER_WINDOW + (unsigned char)read + 15u);
    /* The 802.11 header follows the descriptor, driver info and shift bytes. */
    frame = read + RX_DESCRIPTOR_SIZE
            + ((XDATA(RX_BUFFER_WINDOW + (unsigned char)read + 2u) & 0x0fu) << 3)
            + (XDATA(RX_BUFFER_WINDOW + (unsigned char)read + 3u) & 3u);
    wowlan_record_rx_matches(flags);
    if (!(XDATA(WOW_WAKE_PENDING) & WOW_PENDING))
        wowlan_record_key_message(frame);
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
