#ifndef RTL8188E_MAILBOXES_H
#define RTL8188E_MAILBOXES_H

#define HOST_WORK_FLAGS 0x803cu
#define HOST_WORK_H2C 2
#define HOST_WORK_C2H 4
#define HOST_QUEUE_LENGTH 10
#define H2C_QUEUE 0x804bu
#define H2C_QUEUE_READ 0x809bu
#define H2C_QUEUE_WRITE 0x809cu
#define H2C_ENTRY_WIDTH 8

unsigned char signal_scheduler_task(unsigned char task);
void collect_host_mailboxes(void);
void handle_host_mailbox_interrupt(void);
void queue_host_work(unsigned char flags);
void queue_controller_event(const volatile __xdata unsigned char *event);
void flush_controller_event(void);
void dispatch_host_command(const volatile __xdata unsigned char *entry);

#endif
