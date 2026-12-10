/* Rate configuration, reports and adaptation. */
#ifndef RTL8188F_RATE_H
#define RTL8188F_RATE_H

void adapt_macid_rate_from_samples(void) __reentrant;
void configure_macid_rate(void) __reentrant;
void handle_rate_feedback_interrupt(void);
/* The RAM-specific continuation of the ROM primary work operation. */
void service_primary_work_followup(void);
void configure_native_macid_rate(void);
unsigned char read_saved_rate_weight(unsigned char index);

#endif
