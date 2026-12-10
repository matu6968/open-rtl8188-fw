; These entries take no arguments. SDCC's LCALL can target ROM directly.

	.include "rom.inc"

	.globl	_rom_snapshot_and_ack_fw_interrupts
	.globl	_rom_snapshot_and_ack_extended_fw_interrupts
	.globl	_rom_snapshot_and_ack_system_interrupts
	.globl	_rom_collect_legacy_host_mailboxes
	.globl	_rom_reset_mcu_peripheral_sfrs
	.globl	_rom_service_host_command_queue
	.globl	_rom_service_secondary_queue

_rom_snapshot_and_ack_fw_interrupts = ROM_SNAPSHOT_AND_ACK_FW_INTERRUPTS
_rom_snapshot_and_ack_extended_fw_interrupts = ROM_SNAPSHOT_AND_ACK_EXTENDED_FW_INTERRUPTS
_rom_snapshot_and_ack_system_interrupts = ROM_SNAPSHOT_AND_ACK_SYSTEM_INTERRUPTS
_rom_collect_legacy_host_mailboxes = ROM_COLLECT_LEGACY_HOST_MAILBOXES
_rom_reset_mcu_peripheral_sfrs = ROM_RESET_MCU_PERIPHERAL_SFRS
_rom_service_host_command_queue = ROM_SERVICE_HOST_COMMAND_QUEUE
_rom_service_secondary_queue = ROM_SERVICE_SECONDARY_QUEUE

	.area	CSEG (CODE)
_rom_write_xdata_page_zero::
	; SDCC passes address:value in DPH:DPL. ROM expects R7 and R5.
	mov	r7,0x83
	mov	r5,0x82
	ljmp	ROM_WRITE_XDATA_PAGE_ZERO

_rom_process_primary_work::
	mov	r7,#0
	ljmp	ROM_PROCESS_PRIMARY_WORK

_rom_service_special_boot::
	mov	r7,#1
	ljmp	ROM_SERVICE_SPECIAL_BOOT
