.text
.p2align 3
.global fl23_osd_cave
fl23_osd_cave:
cmp w20, #17
b.eq 1f
cmp w20, #18
b.eq 2f
cmp w20, #0x10
b resume
1:
mov w16, #11
b 3f
2:
mov w16, #12
3:
stp x23, x24, [sp, #0x30]
stp x25, x26, [sp, #0x40]
str w16, [x1, #0x30]
str wzr, [x1, #0x34]
ldrb w16, [x3, #0x1a0]
strb w16, [x1, #0x3c]
strb wzr, [x1, #0x3d]
b epilogue
.global fl23_playback_cave
fl23_playback_cave:
cmp w1, #22
b.eq 4f
cmp w1, #23
b.eq 5f
cmp w1, #0x15
b pb_resume
4:
movz w0, #0x47e4
b pb_join
5:
movz w0, #0x4b3d
b pb_join
.global fl23_enable_cave
fl23_enable_cave:
cmp w20, #17
b.eq 6f
cmp w20, #18
b.eq 6f
mov x0, x25
b enable_resume
6:
mov x0, x25
bl enable_item
sub w0, w0, #1
cmp w0, #7
b.hi 8f
adr x1, item_groups
ldrb w1, [x1, w0, uxtw]
mov w2, w20
bl ext_row
cbz x0, 9f
ldrb w21, [x0, #12]
b enable_return
8:
mov w21, #0
b enable_return
9:
mov w21, #1
b enable_return
.global fl23_value_3
fl23_value_3:
mov w1, #3
b value_common
.global fl23_value_4
fl23_value_4:
mov w1, #4
b value_common
.global fl23_value_5
fl23_value_5:
mov w1, #5
b value_common
.global fl23_value_6
fl23_value_6:
mov w1, #6
b value_common
.global fl23_value_7
fl23_value_7:
mov w1, #7
b value_common
.global fl23_value_8
fl23_value_8:
mov w1, #8
b value_common
.global fl23_value_9
fl23_value_9:
mov w1, #9
b value_common
.global fl23_value_10
fl23_value_10:
mov w1, #10
b value_common
value_common:
cmp x20, #17
b.eq 10f
cmp x20, #18
b.ne 11f
10:
mov w9, w1
mov w2, w20
mov x10, x30
bl ext_row
mov x30, x10
mov w1, w9
cbz x0, 11f
sub x0, x0, x20, lsl #2
mov w1, #0xea7
add w1, w1, w9, lsl #4
ret
11:
adrp x16, value_wrapper
add x16, x16, :lo12:value_wrapper
sub w0, w1, #3
mov x17, #24
madd x16, x0, x17, x16
add x16, x16, #4
stp x29, x30, [sp, #-0x10]!
br x16
.global fl23_presenter_0
fl23_presenter_0:
mov w9, #0
b presenter_common
.global fl23_presenter_1
fl23_presenter_1:
mov w9, #1
b presenter_common
.global fl23_presenter_2
fl23_presenter_2:
mov w9, #2
b presenter_common
presenter_common:
stp x29, x30, [sp, #-0x30]!
mov x29, sp
stp x0, x9, [sp, #0x10]
ldr w0, [x0, #0x1d58]
bl look_index
str w0, [sp, #0x20]
cmp w0, #17
b.eq 20f
cmp w0, #18
b.eq 20f
ldp x0, x9, [sp, #0x10]
ldp x29, x30, [sp], #0x30
cmp w9, #1
b.eq 31f
b.hi 32f
stp x29, x30, [sp, #-0x40]!
b presenter_resume_0
31:
stp x29, x30, [sp, #-0x40]!
b presenter_resume_1
32:
stp x29, x30, [sp, #-0x40]!
b presenter_resume_2
20:
ldr x0, [sp, #0x10]
bl presenter_item
ldr x9, [sp, #0x18]
ldr w2, [sp, #0x20]
cmp w0, #8
b.hi 28f
cbnz w0, 21f
cmp w9, #1
b.ne 28f
mov w1, #0
b 22f
21:
sub w1, w0, #1
adr x16, item_groups
ldrb w1, [x16, w1, uxtw]
22:
bl ext_row
ldr x9, [sp, #0x18]
cbz x0, 27f
cmp w9, #1
b.eq 24f
b.hi 25f
ldrb w0, [x0, #12]
b 29f
24:
ldr w0, [x0]
b 29f
25:
ldr w0, [x0, #8]
b 29f
27:
cmp w9, #0
cset w0, eq
b 29f
28:
mov w0, #0
29:
ldp x29, x30, [sp], #0x30
ret
.global fl23_preview_cave
fl23_preview_cave:
ldr w2, [x3, #0x10]
cmp w2, #17
b.eq preview_new
cmp w2, #18
b.eq preview_new
b preview_resume
preview_new:
stp x29, x30, [sp, #-48]!
mov x29, sp
stp x19, x20, [sp, #16]
stp x21, x22, [sp, #32]
mov x19, x1
mov x20, x3
mov w21, w2
mov w22, #0
preview_loop:
add w1, w22, #3
mov w2, w21
bl ext_row
cbz x0, preview_unready
ldr w3, [x0]
ldrb w4, [x0, #12]
b preview_store
preview_unready:
mov w3, #0
mov w4, #1
preview_store:
mov x5, #12
madd x5, x22, x5, x19
stp w22, w3, [x5, #0x34]
strb w4, [x5, #0x3c]
add w22, w22, #1
cmp w22, #8
b.ne preview_loop
bl preview_mode
cmp w0, #1
b.eq preview_single
ldr w0, [x20]
cmp w0, #1
b.eq preview_single
str wzr, [x19, #0x94]
ldrb w0, [x19, #0x90]
b preview_exit
preview_single:
ldp w1, w2, [x19, #0x88]
stp w1, w2, [x19, #0x7c]
ldrb w1, [x19, #0x90]
strb w1, [x19, #0x84]
mov w0, #-1
str w0, [x19, #0x88]
str wzr, [x19, #0x8c]
strb wzr, [x19, #0x90]
mov w0, #1
str w0, [x19, #0x94]
preview_exit:
ldp x19, x20, [sp, #16]
ldp x21, x22, [sp, #32]
ldp x29, x30, [sp], #48
ret
.global fl23_refresh_0
fl23_refresh_0:
stp x16, x30, [sp, #-16]!
mov w16, #3
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_0
.global fl23_refresh_1
fl23_refresh_1:
stp x16, x30, [sp, #-16]!
mov w16, #7
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_1
.global fl23_refresh_2
fl23_refresh_2:
stp x16, x30, [sp, #-16]!
mov w16, #8
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_2
.global fl23_refresh_3
fl23_refresh_3:
stp x16, x30, [sp, #-16]!
mov w16, #4
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_3
.global fl23_refresh_4
fl23_refresh_4:
stp x16, x30, [sp, #-16]!
mov w16, #5
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_4
.global fl23_refresh_5
fl23_refresh_5:
stp x16, x30, [sp, #-16]!
mov w16, #6
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_5
.global fl23_refresh_6
fl23_refresh_6:
stp x16, x30, [sp, #-16]!
mov w16, #9
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_6
.global fl23_refresh_7
fl23_refresh_7:
stp x16, x30, [sp, #-16]!
mov w16, #10
bl refresh_common
ldp x16, x30, [sp], #16
b refresh_resume_7
refresh_common:
stp x17, x30, [sp, #-16]!
mrs x17, nzcv
stp x17, x0, [sp, #-16]!
stp x1, x2, [sp, #-16]!
cmp x19, #204
b.eq 40f
cmp x19, #216
b.ne 46f
40:
mov w2, #17
cmp x19, #204
cinc w2, w2, ne
mov w1, w16
bl ext_row
cbz x0, 46f
ldr w24, [x0, #4]
b 47f
46:
ldr x0, [sp, #24]
ldr w24, [x0, x19]
47:
ldp x1, x2, [sp], #16
ldp x17, x0, [sp], #16
msr nzcv, x17
ldp x17, x30, [sp], #16
ret
.global fl23_base_refresh
fl23_base_refresh:
stp x16, x30, [sp, #-16]!
mrs x16, nzcv
stp x16, x17, [sp, #-16]!
stp x0, x2, [sp, #-16]!
cmp x19, #340
b.eq base_refresh_added
cmp x19, #360
b.ne base_refresh_legacy
base_refresh_added:
mov w2, #17
cmp x19, #340
cinc w2, w2, ne
mov w1, #0
bl ext_row
cbz x0, base_refresh_refused
ldr w1, [x0, #4]
cmp w1, #11
b.hi base_refresh_refused
cmp w1, #10
mov w16, #5
csel w1, w16, w1, hs
b base_refresh_done
base_refresh_refused:
mov w1, #0
b base_refresh_done
base_refresh_legacy:
ldr x0, [sp]
ldr w1, [x0, x19]
base_refresh_done:
ldp x0, x2, [sp], #16
ldp x16, x17, [sp], #16
msr nzcv, x16
ldp x16, x30, [sp], #16
b base_refresh_resume
ext_row:
adrp x16, owner_literal
ldr x16, [x16, :lo12:owner_literal]
cbz x16, 12f
sub x16, x16, #16, lsl #12
add x16, x16, #286, lsl #12
movz x0, #0x3246
movk x0, #0x4d33, lsl #16
movk x0, #0x4941, lsl #32
movk x0, #0x314e, lsl #48
ldr x17, [x16]
cmp x17, x0
b.ne 12f
movz x0, #2
movk x0, #1, lsl #32
ldr x17, [x16, #8]
cmp x17, x0
b.ne 12f
sub w2, w2, #17
add w0, w2, w1, lsl #1
mov x17, #24
madd x0, x0, x17, x16
add x0, x0, #16
ret
12:
mov x0, #0
ret
item_groups:
.byte 3,4,5,6,7,8,9,10
.p2align 2
.global fl23_notify_cave
fl23_notify_cave:
mov w16, #10563
sub w16, w1, w16
cmp w16, #22
b.hs 7f
stp x29, x30, [sp, #-0x40]!
mov x29, sp
stp x19, x20, [sp, #0x10]
str x21, [sp, #0x20]
mov x19, x0
mov x20, x2
mov x21, x3
str w1, [sp, #0x3c]
adrp x0, subscribers
add x0, x0, :lo12:subscribers
add x1, sp, #0x3c
bl lookup
cmp x0, #0
mov w1, #3
csel w1, w1, wzr, ne
ldr w2, [sp, #0x3c]
mov x3, x20
mov x4, x21
mov x0, x19
bl scalar
ldr x21, [sp, #0x20]
ldp x19, x20, [sp, #0x10]
ldp x29, x30, [sp], #0x40
ret
7:
stp x29, x30, [sp, #-0x40]!
b notify_resume


.p2align 3
.global fl23_notify_trace
fl23_notify_trace:
stp x16,x17,[sp,#-16]!
mrs x16,nzcv
stp x16,x30,[sp,#-16]!
cmp w1,#0x530
b.ne trace_exit
stp x0,x1,[sp,#-144]!
stp x2,x3,[sp,#16]
stp x4,x5,[sp,#32]
stp x6,x7,[sp,#48]
stp x8,x9,[sp,#64]
stp x10,x11,[sp,#80]
stp x12,x13,[sp,#96]
stp x14,x15,[sp,#112]
stp x18,x19,[sp,#128]
cbz x2,trace_restore
cbz x3,trace_restore
adrp x16,owner_literal
ldr x16,[x16,:lo12:owner_literal]
cbz x16,trace_restore
sub x16,x16,#16,lsl #12
mov x17,#2264
add x16,x16,x17
ldr w0,[x2]
ldr w1,[x3]
ldr x2,[sp,#152]
blr x16
ldr x2,[sp,#152]
adrp x17,notify_resume
add x17,x17,:lo12:notify_resume
movz x16,#21444
movk x16,#76,lsl #16
sub x17,x17,x16
cmp x2,x17
b.ne trace_restore
ldr x3,[sp,#24]
add x17,x29,#0x2c
cmp x3,x17
b.ne trace_restore
ldr x3,[x29,#8]
cbz x3,trace_restore
mov w0,w3
lsr x1,x3,#32
orr x2,x2,#1
adrp x16,owner_literal
ldr x16,[x16,:lo12:owner_literal]
cbz x16,trace_restore
sub x16,x16,#16,lsl #12
mov x17,#2264
add x16,x16,x17
blr x16
ldr x3,[x29,#8]
adrp x17,notify_resume
add x17,x17,:lo12:notify_resume
movz x16,#6056
movk x16,#74,lsl #16
sub x17,x17,x16
cmp x3,x17
b.ne trace_restore
movz x16,#8728
movk x16,#4218,lsl #16
add x2,x17,x16
ldr w2,[x2]
ldr x0,[sp,#16]
ldr w0,[x0]
ldr x1,[sp,#24]
ldr w1,[x1]
adrp x16,owner_literal
ldr x16,[x16,:lo12:owner_literal]
cbz x16,trace_restore
sub x16,x16,#16,lsl #12
mov x17,#39072
add x16,x16,x17
blr x16
ldr x3,[sp,#24]
ldr w1,[x3]
cmp w0,w1
b.eq trace_restore
str w0,[x3]
mov w4,w0
mov w0,w1
mov w1,w4
ldr x2,[sp,#152]
orr x2,x2,#2
adrp x16,owner_literal
ldr x16,[x16,:lo12:owner_literal]
sub x16,x16,#16,lsl #12
mov x17,#2264
add x16,x16,x17
blr x16
trace_restore:
ldp x2,x3,[sp,#16]
ldp x4,x5,[sp,#32]
ldp x6,x7,[sp,#48]
ldp x8,x9,[sp,#64]
ldp x10,x11,[sp,#80]
ldp x12,x13,[sp,#96]
ldp x14,x15,[sp,#112]
ldp x18,x19,[sp,#128]
ldp x0,x1,[sp],#144
trace_exit:
ldp x16,x30,[sp],#16
msr nzcv,x16
ldp x16,x17,[sp],#16
b fl23_notify_cave
