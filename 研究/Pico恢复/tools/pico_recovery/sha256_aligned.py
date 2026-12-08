"""Explicitly aligned vector path with bounded copies for unaligned blocks."""
from pathlib import Path
from sha256_accel import accelerated_header
from build_probe import replace_once
HERE=Path(__file__).resolve().parent
def header(preparation):
    return replace_once(accelerated_header(preparation),'typedef struct {u32 h[8];','typedef struct __attribute__((aligned(16))) {u32 h[8];')
def vector_source():
    text=(HERE/'sha256_armv8.c').read_text(encoding='utf-8')
    start='''{
    uint32x4_t a=vld1q_u32(state),e=vld1q_u32(state+4),initial_a=a,initial_e=e,w[4];'''
    new='''{
    uint32_t aligned_state[8] __attribute__((aligned(16)));
    unsigned char aligned_data[64] __attribute__((aligned(16)));
    uint32_t *destination=state;
    if((uintptr_t)state&15) {for(unsigned i=0;i<8;i++)aligned_state[i]=state[i];state=aligned_state;}
    if((uintptr_t)data&15) {for(unsigned i=0;i<64;i++)aligned_data[i]=data[i];data=aligned_data;}
    state=__builtin_assume_aligned(state,16);data=__builtin_assume_aligned(data,16);
    uint32x4_t a=vld1q_u32(state),e=vld1q_u32(state+4),initial_a=a,initial_e=e,w[4];'''
    text=replace_once(text,start,new)
    text=replace_once(text,'    vst1q_u32(state,vaddq_u32(a,initial_a));vst1q_u32(state+4,vaddq_u32(e,initial_e));',
        '    vst1q_u32(state,vaddq_u32(a,initial_a));vst1q_u32(state+4,vaddq_u32(e,initial_e));\n    if(state!=destination)for(unsigned i=0;i<8;i++)destination[i]=state[i];')
    return text
