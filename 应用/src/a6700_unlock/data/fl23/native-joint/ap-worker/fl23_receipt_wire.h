/* Layout of the offline calibration exchange. No firmware queue is assigned. */
typedef unsigned int u32;
typedef unsigned long long u64;

enum {
    FL23_WIRE_MAGIC = 0x464c3233,
    FL23_WIRE_RECEIPT = 0x434c3234,
    FL23_QUERY = 1, FL23_RESULT = 2, FL23_REVOKE = 3, FL23_REVOKED = 4,
    FL23_REVISION_LIMIT = 0xffffff
};

typedef struct {
    u32 magic;
    u32 kind;
    u64 generation;
    u64 ticket;
    u32 format;
    u32 revision_and_banks;
} Fl23Frame;

_Static_assert(sizeof(Fl23Frame) == 32, "Unexpected calibration frame layout");

static inline int fl23_valid_generation(u64 value) {
    return value && !(value >> 62);
}
