# Pattern rules. Included after chip.mk, which sets SRC_DIRS, HEADERS,
# ASM_INCLUDES, ASFLAGS, SRC_CFLAGS and CODE_BASE.
vpath %.c $(SRC_DIRS)
vpath %.asm $(SRC_DIRS)

$(OBJ)/%.rel: %.c $(HEADERS) $(BUILD_FILES)
	@mkdir -p "$(@D)"
	$(SDCC) $(SRC_CFLAGS) -c -o $@ $<

$(OBJ)/%.rel: %.asm $(ASM_INCLUDES)
	@mkdir -p "$(@D)"
	$(SDAS) -plosgff $(ASFLAGS) "$@" "$<"

%.bin: %.ihx tools/ihxbin.py
	$(PY) tools/ihxbin.py $< $@ $(CODE_BASE)
