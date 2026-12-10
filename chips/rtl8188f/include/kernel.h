/* Task scheduler, workers and periodic diagnostics. */
#ifndef RTL8188F_KERNEL_H
#define RTL8188F_KERNEL_H

void dispatch_host_work(void);
unsigned char can_service_idle_transition(void);
void run_maintenance_worker(void);
void signal_secondary_work(unsigned char flags);
void update_periodic_diagnostics(void);
void service_periodic_radio(void);
void queue_firmware_work(unsigned char flags);
void handle_host_mailbox_interrupt(void);
unsigned char signal_scheduler_task(unsigned char task);
unsigned char wait_for_host_work(void);
void schedule_next_task(void);
void service_periodic_diagnostics(void);

#endif
