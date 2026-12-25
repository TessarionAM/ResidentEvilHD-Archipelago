/* The Mirror, Upside Down and 1996 Traps, drawn by the game itself (client/game_picture.py has the compiled code).

   Called on the game's own thread right before it hands a finished frame to Windows (IDirect3DDevice9::Present), so
   whatever draws later - the Steam overlay and its frame counter, other programs' overlays, this client's windows -
   isn't turned with it. Nothing is kept from one frame to the next (a texture of ours would make the game's own
   device reset fail), and every state that is changed is put back.

   i686-w64-mingw32-gcc -Os -m32 -ffreestanding -fno-asynchronous-unwind-tables -fno-ident -fno-stack-protector \
       -mno-stack-arg-probe -fno-builtin -mno-sse -c game_picture.c                                               */
typedef unsigned int u32;
typedef struct { float x, y, z, w; u32 colour; float u, v; } Vertex;
typedef struct {
    char magic[8];
    u32 left;               /* frames still to draw; the client keeps topping it up */
    u32 mode;               /* 1 left <-> right, 2 up <-> down, 4 the "1996" picture */
    u32 drawn, step, result;
    float half;             /* 0.5, kept here so the code needs no constants of its own */
    Vertex v[6 * 128];
} Data;

#define CALL(o, n, ...) (((long(__stdcall *)())(*(void ***)(o))[n])(o, ##__VA_ARGS__))
#define DROP(o) do { if (o) CALL(o, 2); } while (0)
#define TRY(n, call) do { d->step = n; hr = call; if (hr < 0) goto out; } while (0)

enum { SMALL_W = 320, SMALL_H = 240, LINE_EVERY = 4, LINE_LEVEL = 0xFF909090 };

static __attribute__((always_inline)) inline Vertex *quad(Vertex *p, float x0, float y0, float x1, float y1,
                                                          float u0, float v0, float u1, float v1, u32 colour) {
    int i;
    for (i = 0; i < 6; i++, p++) {                      /* two triangles: 0 1 2, 2 1 3 */
        int c = ((3 << 10 | 1 << 8 | 2 << 6 | 2 << 4 | 1 << 2) >> (2 * i)) & 3;
        p->x = c & 1 ? x1 : x0; p->u = c & 1 ? u1 : u0;
        p->y = c & 2 ? y1 : y0; p->v = c & 2 ? v1 : v0;
        p->z = 0; p->w = 1; p->colour = colour;
    }
    return p;
}

void __cdecl draw(void *dev, Data *d) {
    void *back = 0, *tex = 0, *surf = 0, *mid = 0, *mids = 0, *full = 0, *fulls = 0, *state = 0, *depth = 0, *target[4] = {0, 0, 0, 0};
    u32 desc[8];            /* D3DSURFACE_DESC: format, type, usage, pool, multisample, quality, width, height */
    long hr = 0;
    int i, scene = 0, bound = 0, retro;
    if (!d->left) return;
    d->left--;
    if (!d->mode) return;
    retro = d->mode & 4;
    TRY(1, CALL(dev, 18, 0, 0, 0, &back));
    TRY(2, CALL(back, 12, desc));
    {
        int w = desc[6], h = desc[7];
        TRY(3, CALL(dev, 23, w, h, 1, 1, desc[0], 0, &full, 0));
        TRY(4, CALL(full, 18, 0, &fulls));
        TRY(5, CALL(dev, 34, back, 0, fulls, 0, 0));    /* same size: also right for an anti-aliased picture */
        if (retro) {                                    /* down in two steps, so every pixel counts */
            TRY(6, CALL(dev, 23, SMALL_W * 2, SMALL_H * 2, 1, 1, desc[0], 0, &mid, 0));
            TRY(6, CALL(mid, 18, 0, &mids));
            TRY(6, CALL(dev, 34, fulls, 0, mids, 0, 2));
            TRY(7, CALL(dev, 23, SMALL_W, SMALL_H, 1, 1, desc[0], 0, &tex, 0));
            TRY(7, CALL(tex, 18, 0, &surf));
            TRY(8, CALL(dev, 34, mids, 0, surf, 0, 2));
        }
        TRY(9, CALL(dev, 59, 1, &state));               /* everything, taken now */
        for (i = 0; i < 4; i++) if (CALL(dev, 38, i, &target[i]) < 0) target[i] = 0;
        if (CALL(dev, 40, &depth) < 0) depth = 0;
        bound = 1;
        for (i = 1; i < 4; i++) if (target[i]) CALL(dev, 37, i, 0);
        TRY(10, CALL(dev, 37, 0, back));                /* also sets the whole picture as the viewport */
        CALL(dev, 39, 0);
        scene = CALL(dev, 41) >= 0;
        CALL(dev, 92, 0);
        CALL(dev, 107, 0);
        CALL(dev, 102, 0, 1);
        CALL(dev, 89, 0x144);                           /* place on the screen, colour, texture */
        CALL(dev, 57, 7, 0);   CALL(dev, 57, 8, 3);   CALL(dev, 57, 15, 0);  CALL(dev, 57, 22, 1);
        CALL(dev, 57, 27, 0);  CALL(dev, 57, 28, 0);  CALL(dev, 57, 29, 0);  CALL(dev, 57, 52, 0);
        CALL(dev, 57, 128, 0); CALL(dev, 57, 137, 0); CALL(dev, 57, 152, 0); CALL(dev, 57, 162, -1);
        CALL(dev, 57, 168, 15); CALL(dev, 57, 171, 1); CALL(dev, 57, 174, 0); CALL(dev, 57, 194, 0);
        CALL(dev, 57, 206, 0);
        CALL(dev, 67, 0, 1, 2); CALL(dev, 67, 0, 2, 2); CALL(dev, 67, 0, 4, 2); CALL(dev, 67, 0, 5, 2);
        CALL(dev, 67, 0, 11, 0); CALL(dev, 67, 0, 24, 0); CALL(dev, 67, 1, 1, 1); CALL(dev, 67, 1, 4, 1);
        CALL(dev, 69, 0, 1, 3); CALL(dev, 69, 0, 2, 3); CALL(dev, 69, 0, 5, 1); CALL(dev, 69, 0, 6, 1);
        CALL(dev, 69, 0, 7, 0); CALL(dev, 69, 0, 11, 0);
        CALL(dev, 65, 0, retro ? tex : full);
        {
            int x = 0, y = 0, bw = w, bh = h;
            float a = d->mode & 1 ? 1 : 0, b = d->mode & 2 ? 1 : 0;
            if (retro) {                                /* a 4:3 picture in the middle, black beside it */
                bw = h * 4 / 3 < w ? h * 4 / 3 : w;
                bh = bw * 3 / 4 < h ? bw * 3 / 4 : h;
                x = (w - bw) / 2; y = (h - bh) / 2;
                CALL(dev, 43, 0, 0, 1, 0xFF000000, 0, 0);
            }
            quad(d->v, x - d->half, y - d->half, x + bw - d->half, y + bh - d->half, a, b, 1 - a, 1 - b, -1);
            TRY(11, CALL(dev, 83, 4, 2, d->v, sizeof(Vertex)));
            if (retro) {                                /* one dark line in every four */
                Vertex *p = d->v;
                int line = y, n = 0;
                CALL(dev, 67, 0, 1, 2); CALL(dev, 67, 0, 2, 0);
                CALL(dev, 57, 27, 1); CALL(dev, 57, 19, 1); CALL(dev, 57, 20, 3);
                for (;; line += LINE_EVERY) {
                    int last = line >= y + bh;
                    if (n == 128 || (last && n)) {
                        CALL(dev, 83, 4, n * 2, d->v, sizeof(Vertex));
                        p = d->v; n = 0;
                    }
                    if (last) break;
                    p = quad(p, x - d->half, line - d->half, x + bw - d->half, line + d->half, 0, 0, 0, 0, LINE_LEVEL);
                    n++;
                }
            }
        }
        d->step = 0;
        d->drawn++;
    }
out:
    d->result = hr;
    if (scene) CALL(dev, 42);
    if (bound) {
        for (i = 0; i < 4; i++) if (target[i]) CALL(dev, 37, i, target[i]);
        CALL(dev, 39, depth);
    }
    if (state) CALL(state, 5);
    DROP(depth);
    for (i = 0; i < 4; i++) DROP(target[i]);
    DROP(state); DROP(surf); DROP(tex); DROP(mids); DROP(mid); DROP(fulls); DROP(full); DROP(back);
}
