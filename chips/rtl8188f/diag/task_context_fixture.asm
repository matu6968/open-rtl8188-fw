; Worker addresses from stock CODE 0x880d, used by the differential test.
	.area	CONST (CODE)
_scheduler_task_entries::
	.db	0xbb, 0x20, 0xc0, 0x66, 0xc8, 0x01

; Supply the remaining primary-work routine only in the differential test.
	.globl	_service_primary_work_followup
_service_primary_work_followup = 0x9b57
	.globl	_service_deferred_power_change
	.globl	_service_periodic_radio
_service_deferred_power_change = 0xc17b
_service_periodic_radio = 0xa7ec

; Resume stock immediately after the source readiness helper in uCsim.
	.area	CSEG (CODE)
	.globl	_publish_firmware_ready
_fixture_publish_firmware_ready::
	lcall	_publish_firmware_ready
	ljmp	0xbb64

	.globl	_apply_native_power_mode_parameters
_fixture_power_mode_parameters::
	lcall	_apply_native_power_mode_parameters
	ljmp	0x9091
