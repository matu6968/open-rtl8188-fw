/* Group key renewal while the host sleeps. */
#include "mcs51_access.h"

#include "wowlan.h"

#define RSN_DESCRIPTOR     2
#define KEY_VERSION_AES    2   /* HMAC-SHA1 and AES key wrap */
#define WRAPPED_KEY_SIZE   32  /* one 16-byte key */

/* Offsets into the EAPOL frame. */
#define EAPOL_TYPE         4
#define EAPOL_INFO_HIGH    5
#define EAPOL_INFO_LOW     6
#define EAPOL_COUNTER      9
#define EAPOL_RSC          0x41
#define EAPOL_DATA_LENGTH  0x61
#define EAPOL_DATA         0x63

#define INDEX              0x9626

static unsigned char read_eapol_byte(unsigned char offset)
{
    return read_frame_byte(XDATA(RX_EAPOL) + offset);
}

/* The access point repeats a message it got no reply to, with a new counter.
 * An old or repeated counter is a replay.
 */
static unsigned char accept_replay_counter(void)
{
    unsigned char i;

    for (XDATA(INDEX) = 0; XDATA(INDEX) < 8; ++XDATA(INDEX)) {
        i = read_eapol_byte(EAPOL_COUNTER + XDATA(INDEX));
        XDATA(RX_REPLAY + XDATA(INDEX)) = i;
    }
    for (i = 0; i < 8; ++i) {
        unsigned char received = XDATA(RX_REPLAY + i);
        unsigned char previous = XDATA(EAPOL_REPLAY_COUNTER + i);

        if (received > previous)
            return 1;
        if (received < previous)
            return 0;
    }
    return 0;
}

/* Unwrapping garbles a key that was not wrapped with the key encryption key, so
 * check the RSN key data element that precedes it. The eight bytes before that
 * are the key wrap's own check value.
 */
static const __code unsigned char key_header[6] = { 0xdd, 0x16, 0x00, 0x0f, 0xac, 0x01 };

static unsigned char unwrapped_key_is_valid(void)
{
    unsigned char i;

    for (i = 0; i < sizeof key_header; ++i) {
        if (XDATA(UNWRAPPED_KEY + 8 + i) != key_header[i])
            return 0;
    }
    return 1;
}

/* A repeated message carries the key already in use. Installing it again would
 * reset its packet counter and let old frames be replayed.
 */
static unsigned char key_is_installed(void)
{
    unsigned char i;

    if (XDATA(REPORT_KEY_INDEX) != XDATA(RX_KEY_INDEX))
        return 0;
    for (i = 0; i < 16; ++i) {
        if (XDATA(REPORT_GROUP_KEY + i) != XDATA(UNWRAPPED_KEY + 16 + i))
            return 0;
    }
    return 1;
}

static void install_group_key(void)
{
    unsigned int counter;
    unsigned char i;

    /* The frame gives the key's packet counter, least significant byte first. */
    for (XDATA(INDEX) = 0; XDATA(INDEX) < 6; ++XDATA(INDEX)) {
        i = read_eapol_byte(EAPOL_RSC + XDATA(INDEX));
        XDATA(RX_PN + XDATA(INDEX)) = i;
    }
    counter = REPORT_GROUP_PN + ((unsigned int)XDATA(RX_KEY_INDEX) << 3);
    XDATA(counter) = XDATA(RX_PN);
    XDATA(counter + 1) = XDATA(RX_PN + 1);
    XDATA(counter + 2) = 0;
    XDATA(counter + 3) = (XDATA(RX_KEY_INDEX) << 6) | 0x20;
    for (i = 0; i < 4; ++i)
        XDATA(counter + 4 + i) = XDATA(RX_PN + 2 + i);

    COPY_8(REPORT_GROUP_KEY, UNWRAPPED_KEY + 16);
    COPY_8(REPORT_GROUP_KEY + 8, UNWRAPPED_KEY + 24);
    XDATA(REPORT_KEY_INDEX) = XDATA(RX_KEY_INDEX);
    XDATA(REPORT_REKEYED) |= 1;
    rom_install_group_key(XDATA(RX_KEY_INDEX));
}

/* Whether this is a renewal of one CCMP group key. */
static unsigned char key_frame_is_supported(void)
{
    if (XDATA(GROUP_CIPHER) != CIPHER_CCMP)
        return 0;
    if (read_eapol_byte(EAPOL_TYPE) != RSN_DESCRIPTOR)
        return 0;
    /* MIC and encrypted key data, and a reply wanted. */
    if ((read_eapol_byte(EAPOL_INFO_HIGH) & 0x1d) != 0x11)
        return 0;
    if ((read_eapol_byte(EAPOL_INFO_LOW) & 0x87) != (0x80 | KEY_VERSION_AES))
        return 0;
    if (read_eapol_byte(EAPOL_DATA_LENGTH) != 0)
        return 0;
    if (read_eapol_byte(EAPOL_DATA_LENGTH + 1) != WRAPPED_KEY_SIZE)
        return 0;
    return 1;
}

/* Handle the first message of a group key handshake: check the key, install it
 * and reply. Wake the host for anything this cannot do; the access point
 * repeats the message, so the host can still answer it.
 */
void handle_group_key_frame(void)
{
    unsigned char i;

    if (!key_frame_is_supported()) {
        set_wake_reason(WAKE_GROUP_KEY);
        return;
    }
    if (!accept_replay_counter())
        return;
    for (XDATA(INDEX) = 0; XDATA(INDEX) < WRAPPED_KEY_SIZE; ++XDATA(INDEX)) {
        i = read_eapol_byte(EAPOL_DATA + XDATA(INDEX));
        XDATA(EAPOL_KEY_DATA + XDATA(INDEX)) = i;
    }
    rom_unwrap_group_key();
    if (!unwrapped_key_is_valid()) {
        set_wake_reason(WAKE_GROUP_KEY);
        return;
    }
    XDATA(RX_KEY_INDEX) = XDATA(UNWRAPPED_KEY + 14) & 3;
    if (!key_is_installed())
        install_group_key();

    COPY_8(EAPOL_REPLAY_COUNTER, RX_REPLAY);
    XDATA(EAPOL_DESCRIPTOR) = RSN_DESCRIPTOR;
    rom_send_group_key_reply();
}
