	.area	CSEG (CODE)
	.globl	_initialize_adapter_prefix
	.globl	_publish_source_boot_checkpoint
	.globl	_register_scheduler_task
	.globl	_remove_scheduler_task
	.globl	_wait_for_host_work
	.globl	_signal_scheduler_task
	.globl	_schedule_next_task

source_startup_entry:
	lcall	_initialize_adapter_prefix
_source_startup_initialized::
	mov	r7,#1
	lcall	_register_scheduler_task
	mov	a,r7
	jnz	startup_bad_state
	mov	r7,#2
	lcall	_register_scheduler_task
	mov	a,r7
	jnz	startup_bad_state
	mov	r7,#0
	ljmp	_remove_scheduler_task

; Task one should run only after task two blocks. Signal task two and yield.
diagnostic_task_one:
	mov	a,0x0c
	cjne	a,#1,startup_bad_state
	mov	0x82,#2
	lcall	_signal_scheduler_task
	lcall	_schedule_next_task
	sjmp	startup_bad_state

; Resume through the saved wait frame after task one posts its event.
diagnostic_task_two:
	mov	a,0x0c
	cjne	a,#2,startup_bad_state
	lcall	_wait_for_host_work
	mov	a,0x82
	cjne	a,#4,startup_bad_state
	mov	a,0x0c
	cjne	a,#2,startup_bad_state
	lcall	_publish_source_boot_checkpoint
_source_startup_done::
	sjmp	_source_startup_done

startup_bad_state:
	mov	dptr,#0x01f0
	mov	a,#0xed
	movx	@dptr,a
1$:
	sjmp	1$

	.area	CONST (CODE)
_fw_init_continuation::
_scheduler_task_entries::
	.db	>source_startup_entry, <source_startup_entry
	.db	>diagnostic_task_one, <diagnostic_task_one
	.db	>diagnostic_task_two, <diagnostic_task_two
