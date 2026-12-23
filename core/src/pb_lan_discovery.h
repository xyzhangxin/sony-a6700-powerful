#ifndef PB_LAN_DISCOVERY_H
#define PB_LAN_DISCOVERY_H

/* Advertise one of the PowerBox A names that the web portal knows.
 * This socket does not browse unrelated DNS-SD services. */
#define PB_MDNS_GROUP 0xfb0000e0u /* 224.0.0.251 */
#define PB_MDNS_PORT 0xe914u     /* UDP 5353 */
#define PB_MDNS_SLOTS 16u
#define PB_MDNS_NAME_BYTES 20u

struct pb_lan_discovery {
    long fd;
    u32 interface_ip;
    u32 slot;
    u32 probes;
    u32 announcements;
    u64 check_interface_after;
    u64 send_after;
    u64 answer_after;
};

static int pb_lan_private_ip(u32 ip) {
    u32 a = ip & 255u, b = (ip >> 8) & 255u;
    return a == 10u || (a == 172u && b >= 16u && b <= 31u) || (a == 192u && b == 168u);
}

static u32 pb_mdns_u16(const u8 *p) { return ((u32)p[0] << 8) | p[1]; }

static void pb_mdns_name(u8 *name, u32 slot) {
    static const u8 format[PB_MDNS_NAME_BYTES] = "\x0c" "powerbox-000" "\x05" "local";
    for (u32 i = 0; i < PB_MDNS_NAME_BYTES; i++) name[i] = format[i];
    name[10] = '0' + (u8)(slot / 100u);
    name[11] = '0' + (u8)(slot / 10u % 10u);
    name[12] = '0' + (u8)(slot % 10u);
}

/* Advance over a DNS name and compare its expanded form with our alias.
 * A pointer must lead backwards. The label budget also bounds cyclic input. */
static int pb_mdns_read_name(const u8 *packet, u32 size, u32 *off, const u8 *expected) {
    u32 next = *off, matched = 0u;
    int jumped = 0, equal = 1;
    for (u32 labels = 0; labels < 128u && next < size; labels++) {
        u32 n = packet[next++];
        if (n >= 192u) {
            if (next == size) return -1;
            u32 pointer = ((n & 63u) << 8) | packet[next++];
            if (pointer >= next - 2u) return -1;
            if (!jumped) *off = next;
            jumped = 1;
            next = pointer;
            continue;
        }
        if (n > 63u || n > size - next) return -1;
        if (matched >= PB_MDNS_NAME_BYTES || n != expected[matched]) equal = 0;
        matched++;
        for (u32 i = 0; i < n && equal; i++) {
            u8 c = packet[next + i];
            if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
            if (matched + i >= PB_MDNS_NAME_BYTES || c != expected[matched + i]) equal = 0;
        }
        matched += n;
        next += n;
        if (!n) {
            if (!jumped) *off = next;
            return equal && matched == PB_MDNS_NAME_BYTES;
        }
    }
    return -1;
}

enum { PB_MDNS_QUESTION = 1, PB_MDNS_CONFLICT = 2 };

static int pb_mdns_inspect(const u8 *packet, u32 size, const struct pb_lan_discovery *state) {
    if (size < 12u || (packet[2] & 0x78u)) return 0;
    u8 name[PB_MDNS_NAME_BYTES];
    pb_mdns_name(name, state->slot);
    u32 off = 12u, questions = pb_mdns_u16(packet + 4u);
    u32 answers = pb_mdns_u16(packet + 6u), authority = pb_mdns_u16(packet + 8u);
    int response = (packet[2] & 128u) != 0, outcome = 0;
    for (u32 i = 0; i < questions; i++) {
        int match = pb_mdns_read_name(packet, size, &off, name);
        if (match < 0 || size - off < 4u) return 0;
        u32 type = pb_mdns_u16(packet + off), class = pb_mdns_u16(packet + off + 2u) & 32767u;
        if (!response && match && class == 1u && (type == 1u || type == 255u))
            outcome |= PB_MDNS_QUESTION;
        off += 4u;
    }
    for (u32 i = 0; i < answers + authority; i++) {
        int match = pb_mdns_read_name(packet, size, &off, name);
        if (match < 0 || size - off < 10u) return 0;
        u32 type = pb_mdns_u16(packet + off), class = pb_mdns_u16(packet + off + 2u) & 32767u;
        u32 rdlen = pb_mdns_u16(packet + off + 8u);
        int alive = packet[off + 4u] || packet[off + 5u] || packet[off + 6u] || packet[off + 7u];
        off += 10u;
        if (rdlen > size - off) return 0;
        if (match && type == 1u && class == 1u && rdlen == 4u) {
            const u8 *ours = (const u8 *)&state->interface_ip;
            for (u32 j = 0; j < 4u; j++) {
                if (packet[off + j] == ours[j]) continue;
                /* Existing records win. Simultaneous probes compare A data in wire order. */
                if ((response && alive) || (!response && i >= answers &&
                    state->probes < 4u && packet[off + j] > ours[j]))
                    outcome |= PB_MDNS_CONFLICT;
                break;
            }
        }
        off += rdlen;
    }
    return outcome;
}

static long pb_mdns_listen(u32 ip) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80800 /* CLOEXEC | NONBLOCK */, 0, 0, 0, 0);
    if (fd < 0) return -1;
    static const int one = 1, ttl = 255;
    const struct pb_sockaddr_in address = {.sin_family = AF_INET, .sin_port = PB_MDNS_PORT};
    const u32 membership[2] = {PB_MDNS_GROUP, ip};
    if (pb_sc(SYS_SETSOCKOPT, fd, SOL_SOCKET, SO_REUSEADDR, (long)&one, sizeof(one), 0) == 0 &&
        pb_sc(SYS_BIND, fd, (long)&address, sizeof(address), 0, 0, 0) == 0 &&
        pb_sc(SYS_SETSOCKOPT, fd, 0, 35 /* IP_ADD_MEMBERSHIP */, (long)membership, sizeof(membership), 0) == 0 &&
        pb_sc(SYS_SETSOCKOPT, fd, 0, 32 /* IP_MULTICAST_IF */, (long)&ip, sizeof(ip), 0) == 0 &&
        pb_sc(SYS_SETSOCKOPT, fd, 0, 33 /* IP_MULTICAST_TTL */, (long)&ttl, sizeof(ttl), 0) == 0)
        return fd;
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return -1;
}

static void pb_mdns_send(const struct pb_lan_discovery *state, int probe, u8 ttl,
                         const struct pb_sockaddr_in *legacy, const u8 *query) {
    static const struct pb_sockaddr_in group = {
        .sin_family = AF_INET, .sin_port = PB_MDNS_PORT, .sin_addr = PB_MDNS_GROUP,
    };
    u8 out[12u + PB_MDNS_NAME_BYTES * 2u + 14u + 4u] = {0};
    u32 off = 12u;
    if (probe || legacy) {
        out[5] = 1u;
        pb_mdns_name(out + off, state->slot);
        off += PB_MDNS_NAME_BYTES;
        out[off + 1u] = probe ? 255u : 1u;
        out[off + 3u] = 1u;
        off += 4u;
    }
    if (probe) out[9] = 1u;
    else {
        out[2] = 0x84u;
        out[7] = 1u;
        if (legacy) { out[0] = query[0]; out[1] = query[1]; }
    }
    if (probe || legacy) {
        out[off++] = 0xc0u;
        out[off++] = 12u;
    } else {
        pb_mdns_name(out + off, state->slot);
        off += PB_MDNS_NAME_BYTES;
    }
    out[off + 1u] = 1u; /* A */
    out[off + 2u] = probe || legacy ? 0u : 128u;
    out[off + 3u] = 1u; /* IN */
    out[off + 7u] = ttl;
    out[off + 9u] = 4u;
    for (u32 i = 0; i < 4u; i++) out[off + 10u + i] = ((const u8 *)&state->interface_ip)[i];
    const struct pb_sockaddr_in *destination = legacy ? legacy : &group;
    (void)pb_sc(206 /* sendto */, state->fd, (long)out, off + 14u, 0,
                (long)destination, sizeof(*destination));
}

static void pb_lan_close(struct pb_lan_discovery *state) {
    if (state->fd < 0) return;
    if (state->announcements) pb_mdns_send(state, 0, 0u, 0, 0);
    pb_sc(SYS_CLOSE, state->fd, 0, 0, 0, 0, 0);
    state->fd = -1;
}

static void pb_lan_poll(struct pb_lan_discovery *state, u64 now) {
    if (now >= state->check_interface_after) {
        state->check_interface_after = now + 2000000000ULL;
        u32 ip = pb_wlan_ipv4();
        if (ip != state->interface_ip || state->fd < 0) {
            pb_lan_close(state);
            state->interface_ip = ip;
            state->probes = state->announcements = 0u;
            state->answer_after = 0u;
            state->slot = 1u + ((ip >> 24) ^ (ip >> 16 & 255u)) % PB_MDNS_SLOTS;
            state->send_after = now + (now % 250000000ULL);
            if (pb_lan_private_ip(ip)) state->fd = pb_mdns_listen(ip);
        }
    }
    if (state->fd < 0) return;
    for (u32 i = 0; i < 8u; i++) {
        u8 packet[512];
        struct pb_sockaddr_in peer = {0};
        u32 peer_len = sizeof(peer);
        long size = pb_sc(207 /* recvfrom */, state->fd, (long)packet, sizeof(packet),
                          0x20 /* MSG_TRUNC */, (long)&peer, (long)&peer_len);
        if (size < 0) break;
        if (size > (long)sizeof(packet) || peer_len != sizeof(peer) || peer.sin_family != AF_INET ||
            !peer.sin_port || peer.sin_addr == state->interface_ip || !pb_lan_private_ip(peer.sin_addr)) continue;
        int message = pb_mdns_inspect(packet, (u32)size, state);
        if (message & PB_MDNS_CONFLICT) {
            state->slot = state->slot % PB_MDNS_SLOTS + 1u;
            state->probes = state->announcements = 0u;
            state->send_after = now + 1000000000ULL;
        } else if ((message & PB_MDNS_QUESTION) && state->announcements && now >= state->answer_after) {
            const struct pb_sockaddr_in *legacy = peer.sin_port == PB_MDNS_PORT ? 0 : &peer;
            pb_mdns_send(state, 0, legacy ? 10u : 20u, legacy, packet);
            state->answer_after = now + 100000000ULL;
        }
    }
    if (now < state->send_after) return;
    if (state->probes < 3u) {
        pb_mdns_send(state, 1, 20u, 0, 0);
        state->probes++;
        state->send_after = now + 250000000ULL;
    } else if (state->announcements < 2u) {
        state->probes = 4u;
        pb_mdns_send(state, 0, 20u, 0, 0);
        state->announcements++;
        state->send_after = now + 1000000000ULL;
    }
}

#endif
