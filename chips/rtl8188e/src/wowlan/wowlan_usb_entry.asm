	.globl	_wowlan_usb_main

	.area	RESET (ABS,CODE)
	.org	0x4000
	ljmp	wowlan_reset

	.area	CSEG (CODE)
wowlan_reset:
	mov	0xa8,#0
	mov	0xe8,#0
	mov	0xd0,#0
	mov	sp,#0x5f
	ljmp	_wowlan_usb_main
