	.include "rom.inc"

	.area	WOWLAN_CALLBACK (ABS,CODE)
	.org	0x80e9
	ljmp	usb_wake_callback

	.area	CSEG (CODE)
	.globl	_configure_usb_wake_signal

; ROM 0x5fe9 uses this RAM callback when XDATA 0x84a1 bit 1 is set.
usb_wake_callback:
	mov	dpl,r7
	ljmp	_configure_usb_wake_signal

_rom_get_wowlan_wake_pending::
	lcall	ROM_GET_WOWLAN_WAKE_PENDING
	mov	dpl,r7
	ret

_rom_request_wowlan_wake::
	mov	r7,#1
	ljmp	ROM_REQUEST_WOWLAN_WAKE

_rom_trigger_wowlan_gpio::
	mov	r7,dpl
	ljmp	ROM_TRIGGER_WOWLAN_GPIO
