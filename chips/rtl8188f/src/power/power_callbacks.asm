	.area	POWER_CALLBACKS (ABS,CODE)
	.org	0x808f
	ljmp	_native_request_radio_power_transition
	.org	0x8134
	ljmp	_restore_macid_zero_controller
	.org	0x8137
	ljmp	_quiesce_mac_for_power_save
	.org	0x813a
	ljmp	_native_drain_tx_queues

	.globl	_restore_macid_zero_controller
	.globl	_native_request_radio_power_transition
	.globl	_quiesce_mac_for_power_save
	.globl	_drain_tx_queues

	.area	CSEG (CODE)
_native_drain_tx_queues::
	lcall	_drain_tx_queues
	mov	r7,0x82
	ret
