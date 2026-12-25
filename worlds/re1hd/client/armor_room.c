/* The Armor Room's four knights with their parts dealt out anew (client/armor_room.py has the compiled code).

   The game has one function per knight, called every frame while a knight that reached its vent is dealt with
   (0x617270, 0x617960, 0x617D10, 0x618220). They do the same thing for different knights: note that it is in, push the
   others back out that may not be in before it, and for one of them pull another in. This is that function once, with
   who does what in a table.

   i686-w64-mingw32-gcc -Os -m32 -ffreestanding -fno-asynchronous-unwind-tables -fno-ident -fno-stack-protector \
       -mno-stack-arg-probe -fno-builtin -mno-sse -c armor_room.c                                                 */
typedef unsigned int u32;
typedef unsigned char u8;
#define THIS __attribute__((thiscall))
typedef struct {
    u8 pops[4], pulls[4];                               /* per knight: a bit for every knight */
    void **game, **system, **sound;
    void *(THIS *object)(void *, int);                  /* 4F2150 */
    char (THIS *flag)(void *, int);                     /* 6AF060 */
    void (THIS *set)(void *, int);                      /* 6AF430 */
    void (THIS *clear)(void *, int);                    /* 6AF3C0 */
    void (THIS *area_off)(void *, int);                 /* 47DDA0 */
    void (THIS *area_on)(void *, int);                  /* 47E090 */
    void (THIS *lock)(void *, int);                     /* 68CB50: 1 = can't be pushed */
    void (THIS *play)(void *, int, int, void *, void *, int, void *, int);      /* 4E0D10 */
    char (THIS *inside)(void *, void *, void *);           /* 46BB80 */
    void (THIS *story)(void *, int, int);               /* 4919A0 */
    void (THIS *hold)(void *, int);                     /* 4EE3B0 */
    void (THIS *hold2)(void *, int);                    /* 4EE390 */
    void (THIS *let)(void *, int);                      /* 4EE130 */
    void (THIS *let2)(void *, int);                     /* 4EE110 */
    void *wait, *origin;                                /* 6AF170, D58DF0 */
    float frames, speed, *home[4];                      /* 20; units a frame; the z it stands at (CD30A8 ...) */
    u8 free_area[4], in_area[4], vent[4];
} Table;

#define AT(type, p, off) (*(type *)((char *)(p) + (off)))
#define GAME (*t->game)
#define AREAS ((char *)GAME + 0x3A0)

static void sound(const Table *t, int id, int who) {
    t->play(*t->sound, 1, id, AT(void *, GAME, 0x39C), t->object(GAME, who), -1, t->origin, 1);
}

static int all_in(const Table *t, void *ev) {
    return t->flag(ev, 1) && t->flag(ev, 2) && t->flag(ev, 3) && t->flag(ev, 4);
}

void __cdecl knight(void *ev, int me, const Table *t) {
    int i;
    void *o;
    u32 *state = &AT(u32, ev, 0x158), *moving = &AT(u32, ev, 0x160);        /* moving: out bits 0-3, in bits 4-7 */
    if (*state == 0) {
        *moving = 0;
        sound(t, 0x18, me);
        AT(void *, ev, 0xFC) = t->wait;
        AT(float, ev, 0xF8) = t->frames;
        *state = 1;
        return;
    }
    if (*state == 1) {
        if (t->flag(ev, me + 1)) return;
        t->set(ev, me + 1);
        t->area_off(AREAS, t->free_area[me]);
        t->area_on(AREAS, t->in_area[me]);
        if ((o = t->object(GAME, me))) t->lock(o, 1);
        for (i = 0; i < 4; i++) {
            if (t->pops[me] >> i & 1 && t->flag(ev, i + 1)) *moving |= 1u << i;
            if (t->pulls[me] >> i & 1 && !t->flag(ev, i + 1)) *moving |= 16u << i;
        }
        if (*moving) {
            for (i = 0; i < 4; i++) {
                if (*moving >> i & 1) t->clear(ev, i + 1);
                if (*moving >> i & 16) {
                    t->set(ev, i + 1);
                    t->area_off(AREAS, t->free_area[i]);
                    t->area_on(AREAS, t->in_area[i]);
                    t->area_off(AREAS, t->vent[i]);
                }
            }
            if (*moving >> 4 && all_in(t, ev)) {
                t->hold(*t->system, 8);
                t->hold2(*t->system, 0x11);
            }
            t->set(ev, 5);
            for (i = 0; i < 4; i++) {
                if (i != me && (o = t->object(GAME, i))) t->lock(o, 1);
                if (*moving & 17u << i) sound(t, 0x14, i);
            }
        }
        *state = *moving ? 2 : 3;
    }
    if (*state == 2) {
        for (i = 0; i < 4; i++) {
            float z, step = AT(float, ev, 0x1C) * t->speed, home = *t->home[i];
            int up = i & 1, done;                       /* 1 and 3 stand at the low end: out is up for them */
            if (!(*moving & 17u << i) || !(o = t->object(GAME, i))) continue;
            z = AT(float, o, 0x48);
            if (*moving >> i & 1) {
                done = up ? !(home > z) : !(z > home);
                z = done ? home : up ? z + step : z - step;
            } else {
                u32 n = t->vent[i];
                char *area = AT(u32, GAME, 0x474) > n ? AT(char *, AT(char *, GAME, 0x480), n * 4) : 0;
                float at[4];
                at[0] = AT(float, o, 0x40); at[1] = AT(float, o, 0x44); at[2] = z; at[3] = 0;
                done = area && t->inside(AREAS, at, area + 8);
                if (!done) z = up ? z - step : z + step;
            }
            AT(float, o, 0x48) = z;
            AT(float, o, 0x4C) = 0;
            if (done) {
                if (*moving >> i & 16) sound(t, 0x18, i);               /* going out ends without a sound */
                else {
                    t->area_on(AREAS, t->free_area[i]);
                    t->area_off(AREAS, t->in_area[i]);
                    AT(u32, GAME, 0x66C) &= ~(1u << i);
                    t->area_on(AREAS, t->vent[i]);
                }
                *moving &= ~(17u << i);
            }
        }
        if (*moving) return;
        *state = 3;
    }
    if (*state == 3) {
        if (t->pulls[me] && all_in(t, ev)) {
            t->story((char *)GAME + 0x1F8, 1, 0x97);
            t->let(*t->system, 8);
            t->let2(*t->system, 0x11);
        }
        t->clear(ev, 5);
        for (i = 0; i < 4; i++)
            if (i != me && (o = t->object(GAME, i))) t->lock(o, t->flag(ev, i + 1) ? 1 : 0);
        ((void (THIS *)(void *))(*(void ***)ev)[15])(ev);
    }
}
