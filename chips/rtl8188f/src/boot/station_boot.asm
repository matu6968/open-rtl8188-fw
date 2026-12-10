	.include "rom.inc"

	.area	CSEG (CODE)
	.globl	_initialize_adapter_prefix
	.globl	_register_scheduler_task
	.globl	_initialize_controller
	.globl	_initialize_station_defaults
	.globl	_publish_firmware_ready
	.globl	_await_analog_startup
	.globl	_load_station_efuse_options
	.globl	_remove_scheduler_task
	.globl	_report_station_efuse
	.globl	_rom_write_xdata_page_zero
	.globl	_run_maintenance_worker
	.globl	_dispatch_host_work

station_boot:
	lcall	_initialize_adapter_prefix
	mov	r7,#1
	lcall	_register_scheduler_task
	mov	dptr,#0x9208
	mov	a,#2
	movx	@dptr,a
	mov	r7,a
	lcall	_register_scheduler_task
	mov	dptr,#0x9208
	movx	a,@dptr
	inc	a
	movx	@dptr,a
	lcall	_initialize_controller
	lcall	_initialize_station_defaults
	lcall	_publish_firmware_ready

; Stock 0xbb64. Enable firmware interrupts, finish analog startup and
; remove the bootstrap task so the scheduler enters the runtime worker.
_station_after_ready::
	mov	0x20,#0xff
	lcall	ROM_ENABLE_FIRMWARE_INTERRUPTS
	mov	dptr,#0x01a0
	movx	a,@dptr
	cjne	a,#0xfd,analog_startup
	mov	dpl,#0
	lcall	_report_station_efuse
analog_startup:
	lcall	_await_analog_startup
	mov	dptr,#0x0081
	movx	a,@dptr
	orl	a,#0x04
	mov	dph,#0x81
	mov	dpl,a
	lcall	_rom_write_xdata_page_zero
	mov	dptr,#0x01e4
	mov	a,#4
	movx	@dptr,a
	inc	dptr
	clr	a
	movx	@dptr,a
	lcall	_load_station_efuse_options
	mov	r7,#0
	ljmp	_remove_scheduler_task

	.area	CONST (CODE)
_fw_init_continuation::
_scheduler_task_entries::
	.db	>station_boot, <station_boot
	.db	>_run_maintenance_worker, <_run_maintenance_worker
	.db	>_dispatch_host_work, <_dispatch_host_work
