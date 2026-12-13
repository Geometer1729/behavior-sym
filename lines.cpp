// Fast screening for ordinary diagrams. Always recheck results with WeakC4.
#include <bit>
#include <cstdint>
#include <initializer_list>

namespace {
using Bits = uint64_t;
constexpr Bits bottom = ((1ULL << 49) - 1) / 127;
constexpr Bits board = bottom * 63;

// The unoccupied squares that would complete a line for this player.
inline Bits threats(Bits p) {
    Bits result = (p << 1) & (p << 2) & (p << 3);
    for (int s : {6, 7, 8}) {
        Bits up = (p << s) & (p << (2 * s));
        Bits down = (p >> s) & (p >> (2 * s));
        result |= (up & ((p << (3 * s)) | (p >> s)))
                | (down & ((p >> (3 * s)) | (p << s)));
    }
    return result;
}

struct Entry {
    Bits key;
    uint64_t generation;
};
Entry cache[1 << 16];
uint64_t generation;
Bits levels[10];
int visited;

inline Bits choose(Bits moves) {
    for (Bits level : levels) {
        Bits m = moves & level;
        if (std::has_single_bit(m)) return m;
    }
    return 0;
}

template<bool backwards>
bool wins(Bits r, Bits occupied) {
    ++visited;
    Bits moves = (occupied + bottom) & board;
    if (!moves) return false;
    if (threats(r) & moves) return true;
    Bits key = occupied + bottom + r;
    Entry &slot = cache[(key * 0x9e3779b97f4a7c15ULL) >> 48];
    if (slot.generation == generation && slot.key == key) return true;
    Bits yellow = occupied ^ r;
    Bits danger = threats(yellow);
    Bits m = danger & moves;
    if (m && !std::has_single_bit(m)) return false;  // Two forced blocks.
    if (!m) {
        m = choose(moves);
        if (!m) return false;
    }
    Bits replies = (occupied + m + bottom) & board;
    if (!replies || (danger & replies)) return false;
    // If Red threatens an immediate win, only the blocking reply can matter.
    Bits blocks = threats(r | m) & replies;
    if (blocks) replies = blocks & -blocks;
    while (replies) {
        Bits b = backwards ? std::bit_floor(replies) : replies & -replies;
        if (!wins<backwards>(r | m, occupied | m | b)) return false;
        replies ^= b;
    }
    slot = {key, generation};
    return true;
}
}  // namespace

static void load(const char *digits) {
    for (Bits &level : levels) level = 0;
    for (int i = 0; i < 42; ++i)
        levels[digits[i] - '0'] |= 1ULL << (7 * (i % 7) + 5 - i / 7);
}

// A win is -1. Rank near misses by how many Red turns were explored before
// a failure, trying both leftmost and rightmost Yellow replies first.
extern "C" int play(const char *digits, const char *position, bool rank) {
    load(digits);
    Bits occupied = 0, r = 0;
    for (int i = 0; position[i]; ++i) {
        Bits move = (occupied + bottom) & (63ULL << (7 * (position[i] - '1')));
        occupied |= move;
        if (!(i & 1)) r |= move;
    }
    ++generation;
    visited = 0;
    if (wins<false>(r, occupied)) return -1;
    if (!rank) return visited;
    int forward = visited;
    ++generation;
    visited = 0;
    wins<true>(r, occupied);
    return forward < visited ? forward : visited;
}

extern "C" bool matches(const char *digits, const uint64_t *rows, int n) {
    load(digits);
    for (int i = 0; i < n; i += 2)
        if (choose(rows[i]) != rows[i+1]) return false;
    return true;
}
