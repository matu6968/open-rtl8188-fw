	.area	CSEG (CODE)
	.globl	_update_periodic_diagnostics

_service_periodic_diagnostics::
	setb	c
	jbc	0xaf,1$
	clr	c
1$:
	push	0xd0
	lcall	_update_periodic_diagnostics
	pop	0xd0
	mov	0xaf,c
	ret
