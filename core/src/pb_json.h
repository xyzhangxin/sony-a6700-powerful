#ifndef PB_JSON_H
#define PB_JSON_H
struct pb_buf {
    char *data;
    u64   cap;
    u64   len;
};

static void jb_init(struct pb_buf *b, char *mem, u64 cap) {
    b->data = mem; b->cap = cap; b->len = 0;
    if (cap) b->data[0] = 0;
}

static void jb_raw(struct pb_buf *b, const char *s, u64 n) {
    if (b->len + n + 1u > b->cap) return;
    memcpy(b->data + b->len, s, n);
    b->len += n;
    b->data[b->len] = 0;
}

static void jb_str(struct pb_buf *b, const char *s) {
    jb_raw(b, s, pb_strlen(s, 65535u));
}

static void jb_u64(struct pb_buf *b, u64 v) {
    char tmp[24];
    u32 n = 0;
    do { tmp[n++] = (char)('0' + (v % 10u)); v /= 10u; } while (v);
    while (n) jb_raw(b, &tmp[--n], 1);
}

static void jb_i64(struct pb_buf *b, i64 v) {
    if (v < 0) { jb_raw(b, "-", 1); jb_u64(b, (u64)(-v)); }
    else jb_u64(b, (u64)v);
}

static void jb_qstr(struct pb_buf *b, const char *s) {
    jb_raw(b, "\"", 1);
    for (u32 i = 0; s[i] && i < 160u; ++i) {
        char c = s[i];
        if (c == '"' || c == '\\') { jb_raw(b, "\\", 1); jb_raw(b, &c, 1); }
        else if ((u8)c >= 32u) jb_raw(b, &c, 1);
    }
    jb_raw(b, "\"", 1);
}


#endif
