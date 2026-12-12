; Wake on WLAN callbacks and boot ROM bridges.
	.include "rom.inc"

; These match wowlan.h.
RX_PACKET		= 0x9600
RX_FRAME		= 0x9602
RX_SENDER_MAC		= 0x961a
RX_SENDER_IP		= 0x9620
REPORT_GROUP_KEY	= 0x957a
EAPOL_KEY_DATA		= 0x87ef
KEY_ENCRYPTION_KEY	= 0x875c
UNWRAPPED_KEY		= 0x8c89

	.area	WOWLAN_CALLBACK (ABS,CODE)
	.org	0x80e9
	ljmp	host_wake_callback

	.area	CSEG (CODE)
	.globl	_signal_host_wake
	.globl	_save_h2c_payload
	.globl	_handle_wowlan_control
	.globl	_handle_remote_wake
	.globl	_handle_wowlan_pages
	.globl	_configure_link_check
	.globl	_rom_h2c_keep_alive
	.globl	_rom_h2c_cipher_info
	.globl	_rom_h2c_offload_pages
	.globl	_rom_h2c_offload_pages_2
	.globl	_rom_enter_wowlan
	.globl	_rom_cache_link_addresses
	.globl	_rom_check_link
	.globl	_rom_run_keep_alive

_rom_h2c_keep_alive = ROM_H2C_KEEP_ALIVE
_rom_h2c_cipher_info = ROM_H2C_CIPHER_INFO
_rom_h2c_offload_pages = ROM_H2C_OFFLOAD_PAGES
_rom_h2c_offload_pages_2 = ROM_H2C_OFFLOAD_PAGES_2
_rom_enter_wowlan = ROM_ENTER_WOWLAN
_rom_cache_link_addresses = ROM_CACHE_LINK_ADDRESSES
_rom_check_link = ROM_CHECK_LINK
_rom_run_keep_alive = ROM_RUN_KEEP_ALIVE

; ROM 0x5fe9 uses this RAM callback when XDATA 0x84a1 bit 1 is set.
host_wake_callback:
	mov	dpl,r7
	ljmp	_signal_host_wake

; Host commands arrive with the Keil payload pointer in R3:R2:R1.
	.macro	command entry, handler
entry::
	lcall	_save_h2c_payload
	ljmp	handler
	.endm

	command	_handle_wowlan_control_entry, _handle_wowlan_control
	command	_handle_remote_wake_entry, _handle_remote_wake
	command	_handle_wowlan_pages_entry, _handle_wowlan_pages

_handle_link_check_entry::
	lcall	_save_h2c_payload
	lcall	ROM_H2C_DISCONNECT_DECISION
	ljmp	_configure_link_check

; Boot ROM functions that return a byte in R7.
	.macro	returns_r7 entry, function
entry::
	lcall	function
	mov	dpl,r7
	ret
	.endm

	returns_r7 _rom_get_wowlan_wake_pending, ROM_GET_WOWLAN_WAKE_PENDING
	returns_r7 _rom_wait_receive_idle, ROM_WAIT_RECEIVE_IDLE
	returns_r7 _rom_receive_dma_state, ROM_RECEIVE_DMA_STATE
	returns_r7 _rom_packet_may_be_released, ROM_PACKET_MAY_BE_RELEASED

_rom_request_wowlan_wake::
	mov	r7,#1
	ljmp	ROM_REQUEST_WOWLAN_WAKE

_rom_trigger_wowlan_gpio::
	mov	r7,dpl
	ljmp	ROM_TRIGGER_WOWLAN_GPIO

_rom_set_gpio_level::
	mov	r7,dph
	mov	r5,dpl
	ljmp	ROM_SET_GPIO_LEVEL

_rom_load_arp_template::
	mov	r7,#1
	ljmp	ROM_LOAD_ARP_TEMPLATE

_rom_load_rekey_material::
	mov	r7,#1
	ljmp	ROM_LOAD_REKEY_MATERIAL

_rom_release_received::
	mov	r6,dph
	mov	r7,dpl
	ljmp	ROM_RELEASE_RECEIVED

; Read the byte at DPL from the start of the frame or its descriptor. The ROM
; wraps the address at the end of the RX FIFO.
_read_descriptor_byte::
	mov	r5,dpl
	mov	dptr,#RX_PACKET
	sjmp	read_rx_byte
_read_frame_byte::
	mov	r5,dpl
	mov	dptr,#RX_FRAME
read_rx_byte:
	lcall	load_r6_r7
	lcall	ROM_READ_RX_BYTE
	mov	dpl,r7
	ret

load_r6_r7:
	movx	a,@dptr
	mov	r6,a
	inc	dptr
	movx	a,@dptr
	mov	r7,a
	ret

_rom_frame_is_unicast_to_us::
	mov	dptr,#RX_FRAME
	lcall	load_r6_r7
	lcall	ROM_FRAME_IS_UNICAST_TO_US
	mov	dpl,r7
	ret

_rom_send_null_frame::
	mov	r7,#0
	mov	r5,#8
	ljmp	ROM_SEND_NULL_FRAME

; The ROM takes the MAC address to reply to through a pointer at 0x9117, and
; the IPv4 address in R3:R2:R1. The next two bytes select an ARP reply.
_rom_send_arp_reply::
	mov	dptr,#0x9117
	mov	a,#1
	movx	@dptr,a
	inc	dptr
	mov	a,#>RX_SENDER_MAC
	movx	@dptr,a
	inc	dptr
	mov	a,#<RX_SENDER_MAC
	movx	@dptr,a
	inc	dptr
	clr	a
	movx	@dptr,a
	inc	dptr
	movx	@dptr,a
	mov	r3,#1
	mov	r2,#>RX_SENDER_IP
	mov	r1,#<RX_SENDER_IP
	ljmp	ROM_SEND_ARP

; AES key unwrap of the 32 bytes at EAPOL_KEY_DATA.
_rom_unwrap_group_key::
	mov	dptr,#0x8aec
	mov	a,#0x10
	movx	@dptr,a
	clr	a
	inc	dptr
	movx	@dptr,a
	inc	dptr
	movx	@dptr,a
	mov	r3,#0x20
	mov	r4,a
	mov	r5,a
	mov	r6,a
	mov	r7,a
	lcall	ROM_SET_UP_CRYPTO
	mov	dptr,#0x8afb
	mov	a,#1
	movx	@dptr,a
	inc	dptr
	mov	a,#>EAPOL_KEY_DATA
	movx	@dptr,a
	inc	dptr
	mov	a,#<EAPOL_KEY_DATA
	movx	@dptr,a
	inc	dptr
	mov	a,#1
	movx	@dptr,a
	inc	dptr
	mov	a,#>UNWRAPPED_KEY
	movx	@dptr,a
	inc	dptr
	mov	a,#<UNWRAPPED_KEY
	movx	@dptr,a
	inc	dptr
	mov	a,#0x20
	movx	@dptr,a
	mov	r3,#1
	mov	r2,#>KEY_ENCRYPTION_KEY
	mov	r1,#<KEY_ENCRYPTION_KEY
	ljmp	ROM_AES_KEY_UNWRAP

; Write the key at REPORT_GROUP_KEY to the CAM entry of the key index in DPL.
_rom_install_group_key::
	mov	r7,dpl
	mov	r3,#1
	mov	r2,#>REPORT_GROUP_KEY
	mov	r1,#<REPORT_GROUP_KEY
	ljmp	ROM_INSTALL_GROUP_KEY

_rom_send_group_key_reply::
	mov	r6,#0
	mov	r7,#2
	mov	r5,#0
	ljmp	ROM_SEND_GROUP_KEY_REPLY

; Copy eight bytes of XDATA to ACC:B from DPTR.
_copy_xdata_8::
	mov	r5,a
	mov	r4,b
	mov	r7,#8
copy_byte:
	movx	a,@dptr
	inc	dptr
	mov	r2,dpl
	mov	r3,dph
	mov	dpl,r4
	mov	dph,r5
	movx	@dptr,a
	inc	dptr
	mov	r4,dpl
	mov	r5,dph
	mov	dpl,r2
	mov	dph,r3
	djnz	r7,copy_byte
	ret
