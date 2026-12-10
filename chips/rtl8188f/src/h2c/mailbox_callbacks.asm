; Fixed RAM entry points called by the factory BootROM.

	.include "rom.inc"

	.area	CALLBACKS (ABS,CODE)
	.org	0x8083
	ljmp	_dispatch_host_command_entry
	.org	0x80c8
	ljmp	_collect_host_mailboxes
	.org	0x80cb
	ljmp	_service_h2c_queue_entry
	.org	0x813d
	ljmp	_set_native_tx_pause_state

	.globl	_dispatch_host_command_entry
	.globl	_collect_host_mailboxes
	.globl	_service_h2c_queue_entry
	.globl	_set_native_tx_pause_state

	.area	CSEG (CODE)
_handle_rom_rssi_command::
	ljmp	ROM_H2C_HANDLE_RSSI_SETTING
