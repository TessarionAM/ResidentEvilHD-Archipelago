/* The woman's portrait in the Large Gallery: her crown, necklace and bracelet get this seed's colours. She is on the model
   that opens at the end (model\ido\ido030\ido030_00_BM, 512 x 1024, DXT1) and, until then, in the room's own background
   pictures 4, 5 and 7 (scr\st01\r117, 1920 x 1440, DXT1, no smaller sizes). Called with every texture the game has just read (portrait.py), before it goes to the
   graphics card; anything that isn't this one is left alone. No game data is in here: only where the jewels are, and how
   to turn one colour into another. */
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;

typedef struct { int x0, y0, x1, y1, is, want; } Jewel;       /* place in the full picture; its colour, the new one */
typedef struct { u32 hash; short box[3][4]; } Back;           /* a background; the jewels in it, in the same order */
typedef struct { u32 painted, seen, hash[4]; Jewel jewel[3]; Back back[3]; } Table;    /* painted: 1 model, 2 4 8 backgrounds */
enum { BACK_W = 1920, BACK_SIZE = 1920 * 1440 / 2 };
enum { GREEN, PURPLE, ORANGE, RED, WHITE };

static u32 fnv(const u8 *p, u32 n) { u32 h = 0x811c9dc5; while (n--) { h ^= *p++; h *= 0x01000193; } return h; }

static u32 fnv4(const u32 *p, u32 n) { u32 h = 0x811c9dc5; for (n >>= 2; n--; ) { h ^= *p++; h *= 0x01000193; } return h; }

static int top(int a, int b) { return a > b ? a : b; }
static int low(int a, int b) { return a < b ? a : b; }

static int jewel_coloured(int is, int r, int g, int b) {
    if (is == GREEN) return g > r + 10 && g > b + 4;
    if (is == PURPLE) return b > g + 10 && r > g - 24;
    return r > b + 34 && r + 40 > g;
}

/* one 565 colour, the same light and shade in another hue */
static u16 turned(u16 c, const Jewel *j) {
    int r = (c >> 11) * 255 / 31, g = (c >> 5 & 63) * 255 / 63, b = (c & 31) * 255 / 31, hi, lo, mid;
    if (!jewel_coloured(j->is, r, g, b)) return c;
    hi = top(r, top(g, b)); lo = low(r, low(g, b));
    if (j->is == PURPLE && j->want != WHITE) lo = lo * 2 / 3;               /* the chain is pale: a little stronger */
    mid = lo + (hi - lo) * 2 / 5;
    if (j->want == WHITE) { r = g = b = hi - (hi - lo) / 5; }
    else if (j->want == GREEN) { g = hi; r = lo; b = lo + (hi - lo) / 4; }
    else if (j->want == ORANGE) { r = low(255, hi + 40); g = mid; b = lo / 2; }
    else if (j->want == RED) { r = hi; g = lo / 2; b = lo + (hi - lo) / 5; }
    else { r = lo + (hi - lo) * 7 / 10; g = lo; b = hi; }
    return (u16)((r * 31 + 127) / 255 << 11 | (g * 63 + 127) / 255 << 5 | (b * 31 + 127) / 255);
}

/* 4 x 4 dots: two colours and which of them (or between them) each dot is. The order of the two says whether there are two
   or one shades in between, so it must stay as it was. */
static void block(u8 *p, const Jewel *j) {
    u16 *c = (u16 *)p, a, b, t;
    u32 *bits = (u32 *)(p + 4), v = *bits;
    int four = c[0] > c[1];
    a = turned(c[0], j); b = turned(c[1], j);
    if (a == c[0] && b == c[1]) return;
    if (four) {
        if (a == b) { if (a & 31) b--; else a++; }
        if (a < b) { t = a; a = b; b = t; v ^= 0x55555555; }
    } else if (a > b) {
        t = a; a = b; b = t;
        v ^= ~(v >> 1) & 0x55555555;                                        /* 0 <-> 1; 2 and 3 as they are */
    }
    c[0] = a; c[1] = b; *bits = v;
}

static void background(u8 *data, Table *t) {
    u32 h = fnv4((const u32 *)data, BACK_SIZE);
    int k, n, x, y;
    for (k = 0; k < 3; k++) {
        const Back *b = &t->back[k];
        if (b->hash != h) continue;
        for (n = 0; n < 3; n++) {
            const Jewel *j = &t->jewel[n];
            if (j->is == j->want) continue;
            for (y = b->box[n][1] >> 2; y <= b->box[n][3] >> 2; y++)
                for (x = b->box[n][0] >> 2; x <= b->box[n][2] >> 2; x++)
                    block(data + (y * (BACK_W / 4) + x) * 8, j);
        }
        t->painted |= 2u << k;
        return;
    }
}

void __cdecl paint(u8 *data, u32 size, Table *t) {
    u32 w = 512, h = 1024, skip, full, k;
    int n, x, y;
    if (size == BACK_SIZE) { background(data, t); return; }
    for (skip = 0; skip < 4; skip++, w >>= 1, h >>= 1) {                    /* lower texture quality: smaller ones only */
        u32 a = w, b = h;
        full = 0;
        for (;;) {
            full += ((a + 3) >> 2) * ((b + 3) >> 2) * 8;
            if (a == 1) break;                                               /* ten of them, the last 1 x 2 */
            a >>= 1; b >>= 1;
        }
        if (size == full) break;
    }
    if (skip == 4 || !t->hash[skip]) return;
    t->seen++;
    if (fnv(data, size) != t->hash[skip]) return;
    for (k = skip; w >= 32; k++) {
        int wide = (int)(w >> 2);
        for (n = 0; n < 3; n++) {
            const Jewel *j = &t->jewel[n];
            if (j->is == j->want) continue;
            for (y = (j->y0 >> k) >> 2; y <= (j->y1 >> k) >> 2; y++)
                for (x = (j->x0 >> k) >> 2; x <= (j->x1 >> k) >> 2; x++)
                    block(data + (y * wide + x) * 8, j);
        }
        data += wide * (h >> 2) * 8;
        w >>= 1; h >>= 1;
    }
    t->painted |= 1;
}
