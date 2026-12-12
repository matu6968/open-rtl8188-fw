/* Wake on WLAN reception. While the host sleeps, the RX DMA is paused and
 * received packets stay in the RX FIFO. The firmware looks at each one, then
 * releases it or wakes the host.
 */
#include "mcs51_access.h"
#include "regs.h"

#include "kernel.h"
#include "rom.h"
#include "wowlan.h"

#define RX_WORK 0x10

#define DESCRIPTOR_SIZE  24
#define DESCRIPTOR_WAKE  15  /* byte that tells why the hardware matched */
#define MATCH_PATTERN    0x20
#define MATCH_UNICAST    0x40
#define MATCH_MAGIC      0x80

#define FRAME_DISASSOCIATION   0xa0
#define FRAME_DEAUTHENTICATION 0xc0

/* 15.2, 0xaf94. */
void handle_wowlan_receive_interrupt(void)
{
    if (XDATA(WOW_OFFLOADS) & OFFLOAD_ENABLE)
        queue_firmware_work(RX_WORK);
}

/* Set RX_FRAME and RX_NEXT from the descriptor at RX_PACKET. Returns 0 for a
 * packet with a CRC or ICV error.
 */
static unsigned char locate_frame(void)
{
    unsigned int offset;
    unsigned int length;
    unsigned char header;

    header = DESCRIPTOR_SIZE + ((read_descriptor_byte(2) & 0x0f) << 3);
    XDATA(RX_HEADER_LENGTH) = header;
    header = read_descriptor_byte(3);
    XDATA(RX_DECRYPTED) = ~header & 0x08;
    XDATA(RX_HEADER_LENGTH) += header & 3;

    offset = ((unsigned int)XDATA(RX_PACKET) << 8) | XDATA(RX_PACKET + 1);
    offset += XDATA(RX_HEADER_LENGTH);
    XDATA(RX_FRAME) = offset >> 8;
    XDATA(RX_FRAME + 1) = offset;

    XDATA(RX_FRAME_TYPE) = read_descriptor_byte(1);
    length = (unsigned int)(XDATA(RX_FRAME_TYPE) & 0x3f) << 8;
    length |= read_descriptor_byte(0);
    offset = ((unsigned int)XDATA(RX_FRAME) << 8) | XDATA(RX_FRAME + 1);
    /* Packets start on eight-byte boundaries. */
    offset = (offset + length + 7) & 0xfff8;
    length = ((unsigned int)XDATA(RX_FIFO_LAST) << 8) | XDATA(RX_FIFO_LAST + 1);
    if (offset > length)
        offset -= length + 1;
    XDATA(RX_NEXT) = offset >> 8;
    XDATA(RX_NEXT + 1) = offset;

    if (XDATA(RX_FRAME_TYPE) & 0xc0)
        return 0;
    return 1;
}

/* Reasons to wake that the hardware found. */
static void check_hardware_match(void)
{
    unsigned char match = read_descriptor_byte(DESCRIPTOR_WAKE);

    if (match & MATCH_UNICAST)
        set_wake_reason(WAKE_UNICAST);
    if (match & MATCH_MAGIC)
        set_wake_reason(WAKE_MAGIC_PACKET);
    if (match & MATCH_PATTERN) {
        set_wake_reason(WAKE_PATTERN);
        XDATA(REPORT_PATTERN) = read_descriptor_byte(16);
    }
}

static unsigned char frame_is_from_access_point(void)
{
    unsigned char i;

    for (i = 0; i < 6; ++i) {
        XDATA(RX_REPLAY) = i;
        if (read_frame_byte(10 + i) != XDATA(WOW_BSSID + XDATA(RX_REPLAY)))
            return 0;
        i = XDATA(RX_REPLAY);
    }
    return 1;
}

static void handle_disconnect_frame(void)
{
    if (!frame_is_from_access_point())
        return;
    if (!(read_frame_byte(4) & 1) && !rom_frame_is_unicast_to_us())
        return;
    if (XDATA(WOW_CONTROL) & WOW_WAKE_ON_DEAUTH) {
        if (XDATA(RX_FRAME_TYPE) == FRAME_DISASSOCIATION)
            set_wake_reason(WAKE_DISASSOCIATED);
        else
            set_wake_reason(WAKE_DEAUTHENTICATED);
    } else if (!(XDATA(WOW_WAKE_PENDING) & 1)) {
        if (XDATA(RX_FRAME_TYPE) == FRAME_DISASSOCIATION)
            lose_link(ASLEEP_DISASSOCIATED);
        else
            lose_link(ASLEEP_DEAUTHENTICATED);
    }
}

/* Offsets into RX_PN of the packet number, most significant byte first. */
static const __code unsigned char ccmp_order[6] = { 7, 6, 5, 4, 1, 0 };
static const __code unsigned char tkip_order[6] = { 7, 6, 5, 4, 0, 2 };

/* Accept a frame only if its packet number is higher than that of the last one
 * with the same key, and remember the number for the wake report.
 */
static unsigned char packet_number_is_new(unsigned int last) __reentrant
{
    unsigned char cipher = XDATA(PAIRWISE_CIPHER);
    unsigned char i;

    if (last != REPORT_PAIRWISE_PN)
        cipher = XDATA(GROUP_CIPHER);
    if (cipher != CIPHER_CCMP && cipher != CIPHER_TKIP)
        return 1;
    for (i = 0; i < 6; ++i) {
        unsigned char at = cipher == CIPHER_CCMP ? ccmp_order[i] : tkip_order[i];
        unsigned char received = XDATA(RX_PN + at);
        unsigned char previous = XDATA(last + at);

        if (received < previous)
            return 0;
        if (received > previous) {
            COPY_8(last, RX_PN);
            return 1;
        }
    }
    return 0;
}

static unsigned char cipher_header_length(unsigned char cipher)
{
    if (cipher == CIPHER_CCMP || cipher == CIPHER_TKIP)
        return 8;
    if (cipher == CIPHER_WEP40 || cipher == CIPHER_WEP104)
        return 4;
    return 0;
}

/* Find the payload of a data frame. Returns 0 unless the frame comes from the
 * access point and, on a protected network, was encrypted and is not a replay.
 */
static unsigned char accept_data_frame(void)
{
    unsigned char multicast = read_frame_byte(4) & 1;
    unsigned char cipher;
    unsigned char length;
    unsigned char i;

    XDATA(RX_KEY_INDEX) = multicast;
    if (!frame_is_from_access_point())
        return 0;
    XDATA(RX_HEADER_LENGTH) = 24;
    if (XDATA(RX_FRAME_TYPE) == 0x88)
        XDATA(RX_HEADER_LENGTH) = 26;

    if (XDATA(PAIRWISE_CIPHER) == CIPHER_NONE)
        return 1;
    if (!(read_frame_byte(1) & 0x40) || !XDATA(RX_DECRYPTED))
        return 0;

    for (i = 0; i < 8; ++i) {
        XDATA(RX_REPLAY) = i;
        length = read_frame_byte(XDATA(RX_HEADER_LENGTH) + i);
        i = XDATA(RX_REPLAY);
        XDATA(RX_PN + i) = length;
    }
    if (XDATA(RX_KEY_INDEX)) {
        cipher = XDATA(GROUP_CIPHER);
        XDATA(RX_HEADER_LENGTH) += cipher_header_length(cipher);
        return packet_number_is_new(REPORT_GROUP_PN + ((XDATA(RX_PN + 3) >> 6) << 3));
    }
    cipher = XDATA(PAIRWISE_CIPHER);
    XDATA(RX_HEADER_LENGTH) += cipher_header_length(cipher);
    return packet_number_is_new(REPORT_PAIRWISE_PN);
}

/* A byte of the payload, which starts with the eight bytes of LLC and SNAP. */
static unsigned char read_payload_byte(unsigned char offset)
{
    return read_frame_byte(XDATA(RX_HEADER_LENGTH) + offset);
}

/* 15.2, 0xbb9a. Answer an ARP request for our address. */
static void handle_arp(void)
{
    unsigned char i;

    /* ARP request. */
    if (read_payload_byte(14) != 0 || read_payload_byte(15) != 1)
        return;
    for (XDATA(RX_REPLAY) = 0; XDATA(RX_REPLAY) < 4; ++XDATA(RX_REPLAY)) {
        i = XDATA(RX_REPLAY);
        i = read_payload_byte(32 + i);
        if (i != XDATA(WOW_IPV4_ADDRESS + XDATA(RX_REPLAY)))
            return;
    }
    if (XDATA(WOW_ARP_ACTION) & 1) {
        set_wake_reason(WAKE_ARP_REQUEST);
        return;
    }
    /* The ROM does not add the TKIP MIC to its reply. */
    if (XDATA(PAIRWISE_CIPHER) == CIPHER_TKIP)
        return;

    /* Sender MAC and IPv4 addresses, which are adjacent. */
    for (XDATA(RX_REPLAY) = 0; XDATA(RX_REPLAY) < 10; ++XDATA(RX_REPLAY)) {
        i = XDATA(RX_REPLAY);
        i = read_payload_byte(16 + i);
        XDATA(RX_SENDER_MAC + XDATA(RX_REPLAY)) = i;
    }
    rom_send_arp_reply();
}

/* 15.2, 0xbf17. EAPOL frames carry key renewals. */
static void handle_eapol(void)
{
    if (!rom_frame_is_unicast_to_us() || read_payload_byte(9) != 3)
        return;
    XDATA(RX_EAPOL) = XDATA(RX_HEADER_LENGTH) + 8;
    if (read_payload_byte(14) & 0x08)
        set_wake_reason(WAKE_PAIRWISE_KEY);
    else if (XDATA(WOW_OFFLOADS) & OFFLOAD_REKEY)
        handle_group_key_frame();
    else if (XDATA(WOW_CONTROL) & WOW_WAKE_ON_REKEY)
        set_wake_reason(WAKE_GROUP_KEY);
}

static void handle_data_frame(void)
{
    unsigned char type;

    if (!accept_data_frame())
        return;
    type = read_payload_byte(6);
    if (type == 0x88) {
        if (read_payload_byte(7) == 0x8e)
            handle_eapol();
    } else if (type == 0x08) {
        if (read_payload_byte(7) == 0x06 && (XDATA(WOW_OFFLOADS) & OFFLOAD_ARP))
            handle_arp();
    }
}

static void inspect_packet(void)
{
    if (!locate_frame())
        return;
    check_hardware_match();
    XDATA(RX_FRAME_TYPE) = read_frame_byte(0) & 0xfc;
    switch (XDATA(RX_FRAME_TYPE)) {
    case 0x08:
    case 0x88:
        handle_data_frame();
        break;
    case FRAME_DISASSOCIATION:
    case FRAME_DEAUTHENTICATION:
        handle_disconnect_frame();
        break;
    }
}

/* 15.2, 0xa3e3. Runs in the host worker with interrupts off. */
void service_wowlan_receive(void)
{
    unsigned char state;

    if (!(XDATA(WOW_OFFLOADS) & OFFLOAD_ENABLE))
        return;
    XDATA(RX_NEXT) = XDATA(0x011f);
    XDATA(RX_NEXT + 1) = XDATA(0x011e);
    for (XDATA(RX_REMAINING) = XDATA(REG_RXDMA_CONTROL + 1); XDATA(RX_REMAINING) != 0;
         --XDATA(RX_REMAINING)) {
        XDATA(RX_PACKET) = XDATA(RX_NEXT);
        XDATA(RX_PACKET + 1) = XDATA(RX_NEXT + 1);
        inspect_packet();
        if (rom_get_wowlan_wake_pending() == 1)
            rom_request_wowlan_wake();
        if (!rom_packet_may_be_released()) {
            /* Leave this packet and the rest to the host. */
            XDATA(WOW_OFFLOADS) &= (unsigned char)~OFFLOAD_ENABLE;
            return;
        }
        state = rom_receive_dma_state();
        if (state != 1) {
            if (state == 2)
                set_wake_reason(WAKE_RX_DMA_NOT_IDLE);
            else
                set_wake_reason(WAKE_RX_DMA_RELEASED);
            rom_request_wowlan_wake();
            return;
        }
        rom_release_received(((unsigned int)XDATA(RX_NEXT) << 8) | XDATA(RX_NEXT + 1));
    }
}
