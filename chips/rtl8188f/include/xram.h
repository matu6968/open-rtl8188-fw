/* RTL8188F firmware state shared between source files.
 *
 * The layout is fixed by the boot ROM, so these are absolute addresses rather
 * than linker-allocated variables. State used by one file is named in that
 * file, as is scratch RAM from 0x9300 up, which unrelated functions reuse.
 */
#ifndef RTL8188F_XRAM_H
#define RTL8188F_XRAM_H

#define STARTUP_CONFIG_PRIMARY 0x84a1
#define HOST_WORK_FLAGS        0x84c1
#define MACID_COUNT            0x85bb
#define MEDIA_CONTROL          0x85bc
#define IRQ_STATE_PENDING      0x85bd
#define IRQ_STATE_PENDING_NEXT 0x85be
#define MEDIA_POWER_STATE      0x85bf
#define POWER_FLAGS            0x85c1
#define POWER_CONTROL          0x85c2
#define POWER_MODE             0x85c5
#define POWER_REQUESTED        0x85c7
#define POWER_CURRENT          0x85c8
#define POWER_INHIBIT          0x85c9
#define HISTOGRAM_COUNT        0x85db
#define HOST_PARAMETER_25      0x8671
#define REPORT_RATE            0x8a71
#define REPORT_SIGNAL          0x8a72
#define TEMPLATE_TX_MODE       0x9209
#define TEMPLATE_RX_MODE       0x920a
#define TEMPLATE_STATE         0x920c
#define MEDIA_FEATURE_CONFIG   0x92bd
#define MEDIA_ROLE_CONFIG      0x92bf
#define MEDIA_FEATURE_STATUS   0x92c3
#define MEDIA_ROLE_STATUS      0x92c4
#define BEACON_TIMING_FLAGS    0x92c9

/* Second byte of a rate report, under its name on the feedback path. */
#define REPORT_STATUS REPORT_SIGNAL

/* Internal RAM: the scheduler's task status array. */
#define TASK_STATUS_BASE 0x81

#endif
