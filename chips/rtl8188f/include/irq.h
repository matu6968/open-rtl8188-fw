/* Firmware and system interrupt dispatch. */
#ifndef RTL8188F_IRQ_H
#define RTL8188F_IRQ_H

void clear_xdata_pair_if_flagged(void);
void dispatch_firmware_interrupt(void);
void dispatch_extended_firmware_interrupt(void);
void trace_interrupt_8023(void);
void trace_and_ack_system_interrupt(void);
void handle_tx_report_interrupt(void);

#endif
