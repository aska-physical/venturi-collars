/*
 * Independent verifier for the Venturi operating envelope.
 * Build with gcc -std=c11 -O3 -Wall -Wextra -Werror.
 */
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef __int128 Int;
typedef struct { Int n, d; } Q;

enum {
    LOW_ACH = 1, LOW_RESERVE = 2, STATIC_LIMIT = 4,
    SPEED_LIMIT = 8, MACH_LIMIT = 16, EXTRACTION_LIMIT = 32
};

static FILE *input;
static unsigned line = 1;
static size_t bytes;

static _Noreturn void reject(const char *reason)
{
    fprintf(stderr, "Rejected near line %u (%s)\n", line, reason);
    exit(1);
}

/* Keep magnitudes <= 2^127 - 1, so abs and unary minus are always defined. */
static const Int min_int = -(((Int)1 << 126) - 1) * 2 - 2;

static Int plus(Int a, Int b)
{
    Int out;
    if (__builtin_add_overflow(a, b, &out) || out == min_int)
        reject("addition overflow");
    return out;
}

static Int times(Int a, Int b)
{
    Int out;
    if (__builtin_mul_overflow(a, b, &out) || out == min_int)
        reject("multiplication overflow");
    return out;
}

static Int gcd(Int a, Int b)
{
    if (a < 0) a = -a;
    if (b < 0) b = -b;
    while (b) {
        Int rem = a % b;
        a = b;
        b = rem;
    }
    return a;
}

static Q integer(Int n)
{
    return (Q){n, 1};
}

static Q fraction(Int n, Int d)
{
    if (d <= 0) reject("non-positive denominator");
    Int g = gcd(n, d);
    return (Q){n / g, d / g};
}

/* Keep checked 128-bit operations out of the caller to bound GCC memory. */
static __attribute__((noinline)) Q add(Q a, Q b)
{
    Int g = gcd(a.d, b.d);
    return fraction(plus(times(a.n, b.d / g), times(b.n, a.d / g)),
                    times(a.d / g, b.d));
}

static Q sub(Q a, Q b)
{
    return add(a, (Q){-b.n, b.d});
}

static __attribute__((noinline)) Q mul(Q a, Q b)
{
    Int g = gcd(a.n, b.d), h = gcd(b.n, a.d);
    return (Q){times(a.n / g, b.n / h), times(a.d / h, b.d / g)};
}

static Q divide(Q a, Q b)
{
    if (b.n == 0) reject("division by zero");
    Q inverse = b.n > 0 ? (Q){b.d, b.n} : (Q){-b.d, -b.n};
    return mul(a, inverse);
}

static Q square(Q x)
{
    return mul(x, x);
}

static void equal(Q actual, Q expected, const char *what)
{
    if (actual.n != expected.n || actual.d != expected.d) reject(what);
}

/* One printable ASCII token with exactly its specified separator. */
static const char *token(int end)
{
    static char buf[81];
    size_t used = 0;
    int ch;
    while ((ch = getc(input)) != end) {
        if (ch < '!' || ch > '~' || used == sizeof buf - 1)
            reject("malformed or truncated record");
        buf[used++] = (char)ch;
    }
    if (!used) reject("empty field");
    bytes += used + 1;
    if (bytes > 4 * 1024 * 1024) reject("file too large");
    if (end == '\n') ++line;
    buf[used] = '\0';
    return buf;
}

static void literal(const char *word, int end)
{
    if (strcmp(token(end), word)) reject(word);
}

static Int decimal(const char **p)
{
    const char *s = *p;
    Int value = 0;
    while (**p >= '0' && **p <= '9') {
        value = plus(times(value, 10), **p - '0');
        ++*p;
    }
    if (*p == s || (*s == '0' && *p != s + 1)) reject("noncanonical decimal");
    return value;
}

static Q read_q(int end)
{
    const char *s = token(end);
    bool neg = *s == '-';
    if (neg) ++s;
    Int n = decimal(&s);
    if ((neg && !n) || *s++ != '/') reject("expected signed fraction");
    Int d = decimal(&s);
    if (*s || !d || gcd(n, d) != 1) reject("expected reduced fraction");
    return (Q){neg ? -n : n, d};
}

static unsigned count(unsigned low, unsigned high)
{
    const char *s = token('\n');
    Int v = decimal(&s);
    if (*s || v < low || v > high) reject("invalid count or flag");
    return (unsigned)v;
}

/* Order signed fractions by continued fractions. Cross products of two
 * representable squared power scores can easily exceed 127 bits. */
static int compare(Q a, Q b)
{
    if ((a.n < 0) != (b.n < 0)) return a.n < 0 ? -1 : 1;
    int sense = 1;
    if (a.n < 0) {
        a.n = -a.n;
        b.n = -b.n;
        sense = -1;
    }
    for (;;) {
        Int x = a.n / a.d, y = b.n / b.d;
        if (x != y) return x > y ? sense : -sense;
        Int r = a.n % a.d, t = b.n % b.d;
        if (!r || !t) return r == t ? 0 : (r ? sense : -sense);
        a = (Q){a.d, r};
        b = (Q){b.d, t};
        sense = -sense;
    }
}

static Q minimum(Q a, Q b)
{
    return compare(a, b) < 0 ? a : b;
}

typedef struct {
    Q rho, area, head, base, reserve, cap, vmax, k;
    Q q, mass, dynamic;
} Plant;

static Plant read_plant(void)
{
    Plant p;
    literal("plant", ' ');
    p.rho = read_q(' ');
    p.area = read_q(' ');
    Q volume = read_q(' ');
    Q ach = read_q(' ');
    p.head = read_q(' ');
    Q fan = read_q(' ');
    Q duct = read_q(' ');
    p.reserve = read_q(' ');
    p.cap = read_q(' ');
    p.vmax = read_q(' ');
    p.k = read_q('\n');
    p.base = add(fan, duct);
    if (p.rho.n <= 0 || p.area.n <= 0 || volume.n <= 0 || ach.n <= 0 ||
        p.head.n <= 0 || fan.n < 0 || duct.n < 0 || p.base.n <= 0 ||
        p.reserve.n < 0 || p.cap.n <= 0 || compare(p.cap, p.head) >= 0 ||
        p.vmax.n <= 0 || p.k.n < 0)
        reject("plant domain");

    literal("reference", ' ');
    p.q = read_q(' ');
    Q u = read_q(' ');
    p.mass = read_q(' ');
    p.dynamic = read_q('\n');
    equal(mul(integer(3600), p.q), mul(volume, ach), "required flow");
    equal(mul(p.area, u), p.q, "inlet continuity");
    equal(p.mass, mul(p.rho, p.q), "mass flow");
    equal(p.dynamic, mul(mul(fraction(1, 2), p.rho), square(u)), "inlet head");
    return p;
}

typedef struct {
    Q losses, extracted, peak_w, last_t, last_drop, last_alpha, ratio;
    unsigned flags, n;
    bool uniform_betz, prior_violation;
} Cascade;

static Cascade read_stages(const Plant *p)
{
    literal("case", ' ');
    unsigned n = count(1, 16);
    Cascade c = {
        .losses = integer(0), .extracted = integer(0), .peak_w = integer(0),
        .n = n, .uniform_betz = true
    };
    for (unsigned i = 0; i < n; ++i) {
        literal("stage", ' ');
        Q r = read_q(' ');
        Q alpha = read_q(' ');
        Q w = read_q(' ');
        Q drop = read_q(' ');
        Q mix = read_q(' ');
        Q friction = read_q(' ');
        Q recovery = read_q(' ');
        Q extraction = read_q('\n');
        if (r.n <= 0 || r.n > r.d || alpha.n < 0 || w.n <= 0)
            reject("stage domain");

        Q throat = mul(p->area, r);
        equal(mul(p->rho, mul(throat, w)), p->mass, "throat continuity");
        Q t = mul(mul(fraction(1, 2), p->rho), square(w));
        equal(add(drop, p->dynamic), t, "contraction");
        /* Since u = r w, the Borda-Carnot loss is t (1-r)^2. */
        equal(mix, mul(t, square(sub(integer(1), r))), "expansion loss");
        equal(friction, mul(p->k, t), "friction loss");
        equal(add(recovery, mix), drop, "diffuser recovery");
        equal(extraction, mul(alpha, t), "turbine pressure drop");
        Q loss = add(sub(drop, recovery), friction);
        if (recovery.n < 0 || compare(loss, mix) < 0) reject("dissipation");
        c.losses = add(c.losses, loss);
        c.extracted = add(c.extracted, extraction);
        if (compare(w, c.peak_w) > 0) c.peak_w = w;
        int betz = compare(alpha, fraction(16, 27));
        if (betz > 0) {
            c.flags |= EXTRACTION_LIMIT;
            if (i + 1 < n) c.prior_violation = true;
        }
        if (betz || (i && compare(c.ratio, r))) c.uniform_betz = false;
        c.ratio = r;
        c.last_t = t;
        c.last_drop = extraction;
        c.last_alpha = alpha;
    }
    return c;
}

/* For fixed earlier stages, the demand is fixed + last_t * alpha.
 * The speed ceiling gives a lower bound, the pressure gates open uppers. */
static void check_window(const Plant *p, const Cascade *c, Q fixed, Q alpha_static)
{
    Q ceiling = minimum(p->vmax, fraction(1029, 10));
    Q speed_demand = mul(p->head, square(divide(c->peak_w, ceiling)));
    Q lower = divide(sub(speed_demand, fixed), c->last_t);
    if (lower.n < 0) lower = integer(0);
    Q alpha_fan = divide(sub(sub(p->head, p->reserve), fixed), c->last_t);
    Q strict = minimum(alpha_fan, alpha_static);
    Q upper = minimum(fraction(16, 27), strict);
    bool open = compare(upper, strict) == 0;
    int order = compare(lower, upper);
    bool empty = c->prior_violation || order > 0 || (!order && open);
    unsigned kind = empty ? 0 : (open ? 2 : 1);

    literal("window", ' ');
    equal(read_q(' '), alpha_fan, "fan threshold");
    equal(read_q(' '), lower, "minimum load coefficient");
    equal(read_q(' '), upper, "limiting load coefficient");
    if (count(0, 2) != kind) reject("window type");
    int at_upper = compare(c->last_alpha, upper);
    bool inside = !empty && compare(c->last_alpha, lower) >= 0 &&
                  (at_upper < 0 || (!at_upper && !open));
    if (inside != (c->flags == 0)) reject("window membership");
}

/* Grid alignment and adjacent strict inequalities prove both endpoints
 * directly, without constructing a square root or rounding numerically. */
static void check_bounds(Q s, Q q, Q pressure)
{
    literal("bounds", ' ');
    Q lo = read_q(' ');
    Q hi = read_q(' ');
    if (lo.n < 0 || hi.n <= 0 || 1000000 % lo.d || 1000000 % hi.d)
        reject("root grid");
    int left = compare(square(lo), s), right = compare(square(hi), s);
    if (left == 0) {
        equal(hi, lo, "exact root");
    } else {
        if (left > 0 || right <= 0) reject("root enclosure");
        equal(sub(hi, lo), fraction(1, 1000000), "root width");
    }
    Q qlo = mul(q, lo), qhi = mul(q, hi);
    equal(read_q(' '), qlo, "flow lower bound");
    equal(read_q(' '), qhi, "flow upper bound");
    equal(read_q(' '), mul(qlo, pressure), "power lower bound");
    equal(read_q('\n'), mul(qhi, pressure), "power upper bound");
}

/* Sign of the power derivative after multiplying by the positive
 * n d r^2. An increasing branch can also end on a speed boundary. */
static bool optimum_witness(const Plant *p, const Cascade *c, bool speed_limit)
{
    if (!c->uniform_betz) return false;
    Q nd = mul(integer(c->n), p->dynamic);
    Q lhs = mul(mul(integer(2), add(p->base, nd)), square(c->ratio));
    Q rhs = mul(nd, add(add(c->ratio, p->k), fraction(43, 27)));
    int sign = compare(lhs, rhs);
    return sign == 0 || (speed_limit && sign > 0);
}

static bool check_case(const Plant *p, Q *score, bool *optimum)
{
    Cascade c = read_stages(p);
    literal("balance", ' ');
    equal(read_q(' '), c.losses, "total loss");
    equal(read_q(' '), c.extracted, "total extraction");
    Q s = read_q(' ');
    Q load = add(c.losses, c.extracted);
    Q demand = add(load, p->base);
    equal(mul(demand, s), p->head, "fan equilibrium");
    Q margin = sub(p->head, demand);
    Q headroom = sub(margin, p->reserve);
    Q spare = sub(p->cap, mul(load, s));
    equal(read_q(' '), margin, "choke margin");
    equal(read_q(' '), headroom, "fan reserve");
    equal(read_q(' '), spare, "static budget");

    /* Hold every term except the final turbine fixed. Solve the two
     * equalities in that turbine's coefficient independently. */
    Q fixed = sub(load, c.last_drop);
    Q at_ach = sub(p->head, p->base);
    Q at_cap = mul(p->base, divide(p->cap, sub(p->head, p->cap)));
    equal(read_q(' '), divide(sub(at_ach, fixed), c.last_t), "ACH threshold");
    Q alpha_static = divide(sub(at_cap, fixed), c.last_t);
    equal(read_q('\n'), alpha_static, "static threshold");

    Q speed2 = mul(square(c.peak_w), s);
    if (margin.n < 0) c.flags |= LOW_ACH;
    if (headroom.n <= 0) c.flags |= LOW_RESERVE;
    if (spare.n <= 0) c.flags |= STATIC_LIMIT;
    int velocity = compare(speed2, square(p->vmax));
    int mach = compare(speed2, square(fraction(1029, 10)));
    if (velocity > 0) c.flags |= SPEED_LIMIT;
    if (mach > 0) c.flags |= MACH_LIMIT;

    check_window(p, &c, add(p->base, fixed), alpha_static);
    Q pressure = mul(c.extracted, s);
    check_bounds(s, p->q, pressure);
    literal("flags", ' ');
    if (count(0, 63) != c.flags) reject("operating flags");
    if (c.flags) return false;
    *optimum = optimum_witness(p, &c, velocity == 0 || mach == 0);
    *score = mul(square(pressure), s);  /* P^2 / q^2 */
    return true;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fputs("Usage: venturi_cert_verify FILE|-\n", stderr);
        return 2;
    }
    input = strcmp(argv[1], "-") ? fopen(argv[1], "rb") : stdin;
    if (!input) {
        perror(argv[1]);
        return 1;
    }
    literal("VENTURI", ' ');
    literal("1", '\n');
    Plant p = read_plant();
    literal("cases", ' ');
    unsigned n = count(1, 256), best = 0, optimum = 0;
    Q maximum = integer(0);
    for (unsigned i = 1; i <= n; ++i) {
        Q score;
        bool witness;
        if (!check_case(&p, &score, &witness)) continue;
        if (witness && !optimum) optimum = i;
        if (!best || compare(score, maximum) > 0) {
            maximum = score;
            best = i;
        }
    }
    literal("optimum", ' ');
    if (count(0, n) != optimum) reject("continuous optimum witness");
    literal("best", ' ');
    if (count(0, n) != best) reject("best feasible case");
    if (getc(input) != EOF || ferror(input) || fclose(input)) reject("file ending");
    printf("verified %u cases, best %u\n", n, best);
    return 0;
}
