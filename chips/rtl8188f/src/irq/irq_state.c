#include "mcs51_access.h"
#include "xram.h"

#include "irq.h"

__sbit __at (0xe0) ACC_BIT0;

/* Stock 0xc8d8, called by the 0xb527 ISR when IDATA[0x4c].6 is set.
 * Use ACC for the flag byte to preserve the stock register contract.
 */
void clear_xdata_pair_if_flagged(void)
{
    ACC = XDATA(MEDIA_CONTROL);
    if (ACC_BIT0) {
        XDATA(IRQ_STATE_PENDING) = 0;
        XDATA(IRQ_STATE_PENDING_NEXT) = 0;
    }
}
