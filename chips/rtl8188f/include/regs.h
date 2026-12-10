/* RTL8188F hardware registers, as XDATA addresses.
 *
 * Names follow the recovered code, or the vendor driver headers where the
 * recovered code had none. Registers without a known name stay numeric at
 * their point of use. REG_WOW_WAKE_REASON is the WoWLAN meaning of the
 * firmware debug status byte.
 */
#ifndef RTL8188F_REGS_H
#define RTL8188F_REGS_H

#define REG_SYS_ISO_CTRL          0x0000
#define REG_SYS_ISO_CTRL_HIGH     0x0001
#define REG_RF_CTRL               0x001f
#define REG_PWR_DATA              0x0038
#define REG_MCU_FW_DL             0x0080
#define REG_MAILBOX_ERROR_SLOT    0x008a
#define DIAGNOSTIC_MACID          0x008c
#define DIAGNOSTIC_COMMAND        0x8du
#define DIAGNOSTIC_ARGUMENT       0x008e
#define DIAGNOSTIC_FLAGS          0x8f
#define REG_SYS_CFG               0x00f0
#define REG_CR                    0x0100
#define REG_CR_HIGH               0x0101
#define HOST_LINK_CONTROL         0x0109
#define REG_HIMR                  0x0120
#define REG_CPWM                  0x012f
#define REG_FWIMR                 0x0130
#define REG_FWISR                 0x0134
#define REG_FTIMR                 0x0138
#define BEACON_INTERRUPT_STATUS   0x013b
#define REG_FTISR                 0x013c
#define REG_TCUNIT_BASE           0x0164
#define REG_32K_CTRL              0x0194
#define ANALOG_CONTROL            0x0198
#define ANALOG_STATUS             0x0199
#define ANALOG_REQUEST            0x019a
#define ANALOG_ARGUMENT           0x019b
#define TRANSITION_REASON         0x01b8
#define TRANSITION_GROUP          0x01b9
#define REG_MCUTST1               0x01c0
#define REG_MCUTST2               0x01c1
#define REG_MCUTST4               0x01c3
#define TRACE_LOW                 0x01c4
#define TRACE_HIGH                0x01c5
#define DEBUG_INTERRUPT_STATUS    0x01c6
#define REG_FIRMWARE_DEBUG_STATUS 0x01c7
#define REG_WOW_WAKE_REASON       0x01c7
#define REG_HMTFR                 0x01cc
#define REG_HMBOX0                0x01d0
#define REG_HMBOX_EXT0            0x01f0
#define REG_HMBOX_EXT1            0x01f4
#define REG_TDECTRL               0x0208
#define REG_RXDMA_CONTROL         0x0286
#define DIAGNOSTIC_RESULT         0x02f0
#define REG_TXPKT_EMPTY           0x041a
#define REG_CPU_MGQ_INFORMATION   0x041c
#define REG_HWSEQ_CTRL            0x0423
#define REG_MGQ_BDNY              0x0425
#define REG_RRSR                  0x0440
#define REPORT_PRODUCER           0x047e
#define REPORT_CONSUMER           0x047f
#define HOST_OVERRIDE             0x04a0
#define REG_MACID_SLEEP           0x04d4
#define POWER_STATE_STATUS        0x04e0
#define REG_TXPAUSE               0x0522
#define TX_CONTROL                0x0527
#define REG_TBTT_PROHIBIT         0x0540
#define REG_BCN_CTRL              0x0550
#define REG_DUAL_TSF_RST          0x0553
#define REG_DRVERLYINT            0x0558
#define BEACON_TSF_TIMER          0x0560
#define REG_TX_QUEUE_STATE        0x05f8
#define REG_BWOPMODE              0x0603
#define REG_TCR                   0x0604
#define REG_RCR                   0x0608
#define REG_WOW_CTRL              0x0690
#define REG_PS_RX_INFO            0x0692

#endif
