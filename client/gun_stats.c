/* Guns with other numbers and bonus abilities (gun_stats.py, option random_gun_stats). Every function is called by a small
   stub, with our table last. No decimals here except as whole bit patterns: the game keeps its own in the registers. */
typedef unsigned int u32;
typedef unsigned char u8;
#define AT(type, p, off) (*(type *)((u8 *)(p) + (off)))
#define THIS __attribute__((thiscall))

enum { NONE, PIERCE, SPREAD, CRITICAL, SAVER, VAMPIRE, LAST, BOSS, SLUG };
typedef struct { u32 damage, fire, reload, bonus; } Gun;                    /* %, speed, speed (as decimals), which one */
typedef struct { u32 item, name, shown; } Name;
typedef struct {
    u32 seed, hits, extra, saved, healed;                                   /* counts, for the log */
    u32 **units; void *(THIS *jill)(void *); void *(THIS *held)(void *); int (THIS *hurt)(void *, int, int);
    u32 **system; u32 bosses[8], zombie, crypt;
    u32 last_item;
    Name names[12];
    Gun gun[17];                                                            /* by weapon number = kind of hit */
} Table;

static int chance(Table *t, u32 percent) {
    u32 lo;
    __asm__ __volatile__("rdtsc" : "=a"(lo) : : "edx");
    t->seed = (t->seed ^ lo) * 1664525u + 1013904223u;
    return (t->seed >> 16) % 100 < percent;
}

static void *jill(Table *t) { return *t->units ? t->jill(*t->units) : 0; }

/* health lost by anything: 0x572250(damage, spread) */
int __cdecl hit(void *who, int damage, int spread, Table *t) {
    void *me = jill(t), *held;
    u32 kind = AT(u32, who, 0x13DC), n;
    int before = AT(int, who, 0x13BC), after;
    const Gun *g = 0;
    if (me && who != me && damage > 0 && kind < 17) {
        if (kind == 16) kind = AT(u32, me, 0x15D0);                         /* the Handgun's own critical hit */
        if (kind < 16) g = &t->gun[kind];
    }
    if (g && g->damage) {
        int percent = (int)g->damage;
        t->hits++;
        if (g->bonus == SLUG) percent = percent * 5 / 2;
        else if (g->bonus == CRITICAL && chance(t, 20)) percent *= 3, t->extra++;
        else if (g->bonus == LAST) {
            held = t->held(me);
            if (held && AT(u32, held, 0xFF8) == kind && AT(int, held, 0xFFC) <= 0) percent *= 2, t->extra++;
        } else if (g->bonus == BOSS) {
            u32 is = AT(u32, who, 0);
            for (n = 0; n < 8 && t->bosses[n] != is; n++);
            if (n < 8 || (is == t->zombie && *t->system
                          && (AT(u32, *t->system, 0xE4750) << 8 | AT(u32, *t->system, 0xE4754)) == t->crypt))
                percent = percent * 3 / 2, t->extra++;
        }
        if (percent != 100 && damage < 9999) {
            damage = damage * percent / 100;
            if (damage < 1) damage = 1;
        }
    }
    after = t->hurt(who, damage, spread);
    if (g && g->bonus == VAMPIRE && before > 0 && after <= 0) {
        int now = AT(int, me, 0x13BC), most = AT(int, me, 0x13C0);
        if (now > 0 && now < most) {
            now += most / 20;
            AT(int, me, 0x13BC) = now < most ? now : most;
            t->healed++;
        }
    }
    return after;
}

/* a shot is about to cost its round: 1 = it doesn't */
int __cdecl saved(void *gun, Table *t) {
    u32 kind = AT(u32, gun, 0xFF8);
    if (kind > 16 || t->gun[kind].bonus != SAVER || !chance(t, 25)) return 0;
    t->saved++;
    return 1;
}

/* a new movement has begun (its speed is 1 again): Jill's shots and reloads get the gun's */
void __cdecl moved(void *mover, u32 which, Table *t) {
    void *me = jill(t);
    u32 kind, speed;
    if (!me || (u8 *)mover != (u8 *)me + 0x1000 || (kind = AT(u32, me, 0x15D0)) > 16) return;
    if (which == 0x234 || which == 0x244) speed = t->gun[kind].reload;
    else if ((which >= 0x230 && which <= 0x232) || which == 0x242) speed = t->gun[kind].fire;
    else return;
    if (speed) AT(u32, mover, 0x10) = speed;
}

/* "is it the Magnum?", which goes through three in a line: yes for a gun with either ability */
u32 __cdecl like_magnum(void *me, Table *t) {
    u32 kind = AT(u32, me, 0x15D0);
    return kind < 17 && (t->gun[kind].bonus == PIERCE || t->gun[kind].bonus == SPREAD) ? 3 : kind;
}

/* the second and third target: 0 as always, 1 they needn't be in one line, -1 there are none */
int __cdecl more(void *me, Table *t) {
    u32 kind = AT(u32, me, 0x15D0), bonus = kind < 17 ? t->gun[kind].bonus : NONE;
    return bonus == SPREAD ? 1 : bonus == SLUG ? -1 : 0;
}

/* the name under the cursor in the menu, with the numbers */
u32 __cdecl shown(u32 book, u32 number, Table *t) {
    int n;
    if (book == 3)
        for (n = 0; n < 12; n++)
            if (t->names[n].item && t->names[n].item == t->last_item && t->names[n].name == number) return t->names[n].shown;
    return number;
}
