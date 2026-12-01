SECTIONS { . = 0; .text : { *(.text.stage_entry) *(.text*) } .rodata (READONLY) : { *(.rodata*) } /DISCARD/ : { *(.comment) *(.eh_frame*) } }
