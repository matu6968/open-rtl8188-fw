	.area	CSEG (CODE)
	.globl	_prepare_firmware_boot
	.globl	_register_scheduler_task
	.globl	_initialize_controller
	.globl	_initialize_station_defaults
	.globl	_publish_firmware_ready
	.globl	_finish_firmware_startup
	.globl	_remove_scheduler_task

_rtl8188e_firmware_entry::
	lcall	_prepare_firmware_boot
_rtl8188e_boot_prepared::
	mov	r7,#1
	lcall	_register_scheduler_task
	mov	dptr,#0x81bb
	mov	a,#2
	movx	@dptr,a
	mov	r7,a
	lcall	_register_scheduler_task
	mov	dptr,#0x81bb
	movx	a,@dptr
	inc	a
	movx	@dptr,a
_rtl8188e_tasks_registered::
	lcall	_initialize_controller
	lcall	_initialize_station_defaults
	lcall	_publish_firmware_ready
_rtl8188e_firmware_ready::
	lcall	_finish_firmware_startup
_rtl8188e_boot_task_exit::
	mov	r7,#0
	ljmp	_remove_scheduler_task
