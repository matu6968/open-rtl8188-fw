; Fixed download entry points used by the ROM.
	.area	VECTOR (ABS,CODE)
	.org	0x4000
	ljmp	_rtl8188e_reset_entry
	.org	0x4013
	ljmp	_entry_firmware_interrupt
	.org	0x4043
	ljmp	_entry_system_interrupt
	.org	0x404b
	ljmp	_entry_extended_interrupt

	.globl	_rtl8188e_reset_entry
	.globl	_rtl8188e_firmware_entry
	.globl	_entry_firmware_interrupt
	.globl	_entry_system_interrupt
	.globl	_entry_extended_interrupt
	.globl	_run_host_worker
	.globl	_run_maintenance_worker

	.area	CONST (CODE)
_scheduler_task_entries::
	.db	>_rtl8188e_firmware_entry, <_rtl8188e_firmware_entry
	.db	>_run_maintenance_worker, <_run_maintenance_worker
	.db	>_run_host_worker, <_run_host_worker
