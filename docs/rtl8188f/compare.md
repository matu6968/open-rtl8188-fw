# Stock image and heartbeat under ucsim_51

Engine: `ucsim_51` 0.8.15. XRAM is filled with zero before each run. The
dump file is loaded at address 0 and the image is loaded over it at
`0x8000`, so the dumper bytes in the high half of the dump are not what
executes. ucsim's execution history holds 10000 records; a long repeated
loop crowds out earlier instructions. The instruction counter and the stop
PC come from ucsim's state line.

Reproduce with `python3 chips/rtl8188f/tools/compare.py`.

## Start at the image, PC = 0x8000

Budget 20000 instructions.

The heartbeat reaches `0x8052` (`SJMP $`) and stays there for the rest of
the budget. It does not call below `0x8000`. The only non-zero XRAM bytes
below `0x1000` are the signature: `0x01F0=A5`, `0x01F1=5A`, `0x01F5=A5`.
ucsim prints "maybe not instruction" at `0x8000`; the bytes there are
`LJMP 0x8040`.

The stock payload's first instruction is `LJMP 0x877D`. ucsim runs 6698
instructions, reports a stack overflow with PC driven to 0, and stops at
`0x31CD` (`MOV DPTR,#0x8DA7` in the dumped low half). History still shows
12 calls below `0x8000`:

```
7B3E x3
02D0 x1   31CD x1   5E10 x1   5E8A x1   5E9D x1
5ED5 x1   5EED x1   7B9C x1   7CED x1
```

`7B3E` is also in the static call list from the payload. Non-zero XRAM
below `0x1000` at the stop, values only:

```
0001=04  0080=80  0194=01  0198=80  0199=88  019B=80
```

No role is assigned to those addresses from this one stop. The heartbeat
does not write them. Ten call targets appear only in the stock run.

## Start at ROM reset, PC = 0

Budget 100000 instructions, XRAM still cleared. The stock image and the
heartbeat produce the same trace: 100000 instructions, stop PC `0x74F6`
(`SJMP $`), the same ten calls (`4F87`, `4FEB`, `74C6`, `7612`, `7B3E`,
`7B9C`, `7C34`, `7C5A`, `7C66`, `7CD4`), and one non-zero byte below
`0x1000` (`0x00FD=02`). The signature is not written. The image at
`0x8000` is not entered. The history count for `0x74F6` is 73557 of those
instructions; earlier repeated loops are only partly inside the history
window.

## Differential startup with host state

`make check` seeds XDATA `0x0080` to `0x06`, modelling the
host setting download-ready and checksum-report. Stock and the compiled
reset overlay reach the same state at the `0xBB20` continuation and at
`0xBB64` after setting firmware-ready. Supplying `0x10` to XDATA `0x0199`
at `0xCCB7` lets both reach the worker at `0xC801`. The latter value is a
fixture accepted by the stock analog status poll. See
[reconstruction.md](reconstruction.md) for the covered paths.
