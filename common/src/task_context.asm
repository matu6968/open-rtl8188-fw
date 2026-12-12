; The scheduler packs three stack frames into upper IDATA. Task zero owns
; the active hardware stack at reset. Each saved task has a boundary byte
; at IDATA 0x86 + task. The end of the last saved frame is 0xff.
	.area	HOME (CODE)
	.area	CSEG (CODE)
	.globl	_scheduler_task_entries

current_task = 0x0c
task_status = 0x81
stack_boundary = 0x86
sp = 0x81
acc = 0xe0
ea = 0xaf

; Stock 0x8515. R7 selects the task and receives zero or 0xff. Inserting a
; task reserves its two-byte return frame and moves any adjacent frames.
_register_scheduler_task::
	mov	a,r7
	setb	c
	subb	a,#2
	jc	register_check_slot
register_invalid:
	mov	r7,#0xff
	ret
register_check_slot:
	mov	a,#task_status
	add	a,r7
	add	a,r7
	mov	r0,a
	mov	a,@r0
	jb	0xe5,register_invalid
	clr	ea
	mov	a,@r0
	orl	a,#0x30
	mov	@r0,a
	setb	ea

	mov	r6,current_task
register_shift_upper:
	mov	a,r6
	clr	c
	subb	a,r7
	jnc	register_reserve_active
	inc	r6
	mov	a,#stack_boundary
	add	a,r6
	mov	r0,a
	mov	a,@r0
	mov	r1,a
	inc	r0
	mov	a,@r0
	dec	r0
	cjne	r6,#2,register_upper_end
	mov	a,#0xff
register_upper_end:
	mov	r5,a
register_copy_upper:
	mov	a,r5
	xrl	a,r1
	jz	register_adjust_upper
	inc	r1
	mov	a,@r1
	dec	r1
	dec	r1
	mov	@r1,a
	inc	r1
	inc	r1
	sjmp	register_copy_upper
register_adjust_upper:
	dec	@r0
	dec	@r0
	sjmp	register_shift_upper

register_reserve_active:
	mov	a,r6
	setb	c
	subb	a,r7
	jc	register_shift_lower
	inc	sp
	inc	sp
register_shift_lower:
	mov	a,r6
	setb	c
	subb	a,r7
	jc	register_write_entry
	mov	a,#stack_boundary
	add	a,r6
	mov	r0,a
	inc	r0
	mov	a,@r0
	mov	r1,a
	mov	a,r6
	cjne	a,current_task,register_lower_end
	mov	r1,sp
register_lower_end:
	dec	r0
	inc	@r0
	inc	@r0
	mov	a,@r0
	mov	r5,a
register_copy_lower:
	mov	a,r5
	xrl	a,r1
	jz	register_lower_done
	dec	r1
	dec	r1
	mov	a,@r1
	inc	r1
	inc	r1
	mov	@r1,a
	dec	r1
	sjmp	register_copy_lower
register_lower_done:
	dec	r6
	sjmp	register_shift_lower

register_write_entry:
	mov	a,r7
	add	a,#stack_boundary
	mov	r0,a
	mov	a,@r0
	inc	a
	mov	r0,a
	mov	a,r7
	add	a,r7
	inc	a
	mov	dptr,#_scheduler_task_entries
	movc	a,@a+dptr
	mov	@r0,a
	inc	r0
	mov	a,r7
	add	a,r7
	movc	a,@a+dptr
	mov	@r0,a
	mov	r7,#0
	ret

; Stock 0x844d. Find the next runnable task in ring order. Moving between
; task indices pushes and pops saved frames on the physical 8051 stack.
; The final RET resumes the selected task (or returns in the current one).
_schedule_next_task::
	mov	a,current_task
	mov	r7,a
	rl	a
	add	a,#task_status
	mov	r0,a
find_runnable:
	inc	r7
	inc	r0
	inc	r0
	cjne	r7,#3,inspect_runnable
	mov	r7,#0
	mov	r0,#task_status
inspect_runnable:
	mov	a,@r0
	jnb	0xe4,find_runnable
	nop

restore_higher_frames:
	mov	a,current_task
	clr	c
	subb	a,r7
	jnc	save_higher_frames
	inc	current_task
	mov	a,#stack_boundary
	add	a,current_task
	mov	r0,a
	mov	a,@r0
	mov	r5,a
	mov	@r0,sp
	inc	r0
	mov	a,@r0
	mov	r6,current_task
	cjne	r6,#2,restore_next_boundary
	mov	a,#0xff
restore_next_boundary:
	xch	a,r5
	mov	r0,a
restore_frame_byte:
	mov	a,r0
	xrl	a,r5
	jz	restore_higher_frames
	inc	r0
	mov	a,@r0
	push	acc
	sjmp	restore_frame_byte

save_higher_frames:
	mov	a,current_task
	setb	c
	subb	a,r7
	jc	resume_selected
	mov	a,current_task
	add	a,#stack_boundary+1
	mov	r0,a
	mov	a,@r0
	mov	r6,current_task
	cjne	r6,#2,save_next_boundary
	mov	a,#0xff
save_next_boundary:
	mov	r5,a
	dec	r0
	mov	a,@r0
	xch	a,r5
	mov	r0,a
save_frame_byte:
	mov	a,sp
	xrl	a,r5
	jz	save_frame_boundary
	pop	acc
	mov	@r0,a
	dec	r0
	sjmp	save_frame_byte
save_frame_boundary:
	mov	a,current_task
	add	a,#stack_boundary
	xch	a,r0
	mov	@r0,a
	dec	current_task
	sjmp	save_higher_frames

resume_selected:
	mov	a,current_task
	rl	a
	add	a,#task_status
	mov	r0,a
	mov	r7,#4
	clr	ea
	mov	a,@r0
	jnb	0xe0,resume_no_event
	jbc	0xe2,resume_update_status
resume_no_event:
	mov	r7,#0
	jnb	0xe1,resume_update_status
	jnb	0xe3,resume_update_status
	mov	r7,#8
	anl	a,#0xf4
resume_update_status:
	anl	a,#0x7c
	xch	a,@r0
	setb	ea
	anl	a,#0x80
	orl	0x07,a
	ret

; Stock 0x859e. Remove a registered task. If the task is currently active,
; discard its frame and enter the scheduler with a tail jump.
_remove_scheduler_task::
	mov	a,r7
	setb	c
	subb	a,#2
	jc	remove_check_slot
remove_invalid:
	mov	r7,#0xff
	ret
remove_check_slot:
	mov	a,r7
	rl	a
	add	a,#task_status
	mov	r0,a
	mov	a,@r0
	jnb	0xe5,remove_invalid
	clr	ea
	mov	a,@r0
	anl	a,#0x8c
	mov	@r0,a
	setb	ea
	mov	a,current_task
	cjne	a,0x07,remove_inactive
	mov	a,#stack_boundary
	add	a,r7
	mov	r0,a
	mov	a,@r0
	mov	sp,a
	ljmp	_schedule_next_task
remove_inactive:
	jnc	remove_lower_frames
	mov	a,#stack_boundary+1
	add	a,r7
	mov	r0,a
	mov	a,@r0
	cjne	r7,#2,remove_upper_end
	mov	a,#0xff
remove_upper_end:
	mov	r5,a
	dec	r0
	mov	a,@r0
	mov	r1,a
remove_copy_upper:
	mov	a,#stack_boundary
	add	a,r7
	mov	r0,a
	mov	r3,a
	mov	a,@r0
	mov	r4,a
remove_shift_upper:
	mov	a,r1
	xrl	a,r4
	jz	remove_update_upper
	mov	r0,0x05
	mov	a,@r1
	mov	@r0,a
	dec	r5
	dec	r1
	sjmp	remove_shift_upper
remove_update_upper:
	mov	r0,0x03
	mov	@r0,0x05
	dec	r7
	mov	a,current_task
	cjne	a,0x07,remove_copy_upper
	mov	r7,#0
	ret

remove_lower_frames:
	mov	a,#stack_boundary+1
	add	a,r7
	mov	r0,a
	mov	a,@r0
	mov	r5,a
	dec	r0
	mov	0x01,@r0
remove_copy_lower:
	inc	r7
	mov	a,#stack_boundary
	add	a,r7
	mov	r0,a
	mov	@r0,0x01
	inc	r0
	mov	0x04,@r0
	mov	a,current_task
	cjne	a,0x07,remove_shift_lower
	mov	r4,sp
remove_shift_lower:
	mov	a,r5
	xrl	a,r4
	jz	remove_update_lower
	inc	r5
	inc	r1
	mov	r0,0x05
	mov	a,@r0
	mov	@r1,a
	sjmp	remove_shift_lower
remove_update_lower:
	mov	a,current_task
	cjne	a,0x07,remove_copy_lower
	mov	sp,r1
	mov	r7,#0
	ret

; Stock 0x864e. R7 selects the wait mode, R5 carries the count. The task
; may resume through a different saved call frame after it marks itself
; blocked and enters the scheduler.
_wait_scheduler_event::
	mov	0xf0,r7
	clr	a
	mov	r7,a
	mov	r6,a
	mov	a,current_task
	rl	a
	add	a,#task_status-1
	mov	r0,a
	clr	0xa9
	jnb	0xf7,wait_check_count_mode
	mov	r7,#8
	mov	a,@r0
	jz	wait_set_count
	add	a,r5
	mov	@r0,a
	jz	wait_count_elapsed
	jnc	wait_count_elapsed
	sjmp	wait_count_pending
wait_check_count_mode:
	jnb	0xf1,wait_check_event
wait_set_count:
	mov	a,r5
	mov	@r0,a
	jz	wait_count_elapsed
wait_count_pending:
	mov	r6,#2
wait_check_event:
	inc	r0
	jnb	0xf0,wait_check_cancel
	clr	ea
	mov	a,@r0
	jbc	0xe7,wait_publish_status
	inc	r6
	jnb	0xe2,wait_block
	setb	ea
	mov	r7,#4
	sjmp	wait_consume_event
wait_check_cancel:
	clr	ea
	mov	a,@r0
	jbc	0xe7,wait_publish_status
wait_block:
	anl	a,#0xec
	orl	a,r6
	mov	@r0,a
	setb	ea
	ljmp	_schedule_next_task
wait_count_elapsed:
	mov	r7,#8
	inc	r0
wait_consume_event:
	mov	a,r7
	orl	a,#0x83
	cpl	a
	clr	ea
	anl	a,@r0
wait_publish_status:
	xch	a,@r0
	setb	ea
	anl	a,#0x80
	orl	a,r7
	mov	r7,a
	ret

; SDCC entry used by the host worker. The ROM-style routine returns in R7.
_wait_for_host_work::
	clr	a
	mov	r3,a
	mov	r2,a
	mov	r5,a
	mov	r7,#1
	lcall	_wait_scheduler_event
	mov	0x82,r7
	ret
