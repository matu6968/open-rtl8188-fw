#include "mcs51_access.h"
#include "wowlan.h"

static inline void record_wake_match(unsigned char reason)
{
    XDATA(WOW_WAKE_PENDING) |= WOW_PENDING;
    XDATA(REG_WOW_REASON) = reason;
}

/* Stock 0x59b3–0x59d6. Matching happens in the receive hardware and the
 * descriptor supplies these flags. When more than one matches, the last
 * reason is the one the driver sees on resume.
 */
void wowlan_record_rx_matches(unsigned char flags)
{
    if (flags & WOW_RX_MAGIC)
        record_wake_match(WOW_REASON_MAGIC);
    if (flags & WOW_RX_UNICAST)
        record_wake_match(WOW_REASON_UNICAST);
    if (flags & WOW_RX_PATTERN)
        record_wake_match(WOW_REASON_PATTERN);
}
