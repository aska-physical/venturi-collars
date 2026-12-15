/*
 * Independent ISO C11 exact-Q strict isqrt Venturi enclosure certifier & verifier.
 *
 * Properties:
 *   - Pure ISO C11 (-std=c11 -O3 -Wall -Wextra -Werror -pedantic)
 *   - Zero floating-point types/operations, zero <math.h>, zero __int128
 *   - Zero dynamic allocation (no malloc/calloc/realloc/free)
 *   - Fixed-capacity overflow-checked multi-limb unsigned arithmetic (1536 bits)
 *
 * Usage:
 *   venturi_sqrt_enclosure --certify INPUT_FILE
 *   venturi_sqrt_enclosure --verify  INPUT_FILE CERT_FILE|-
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BIGU_LIMBS 48U
#define MAX_BYTES (4U * 1024U * 1024U)
#define MIN_BITS 16U
#define MAX_BITS 160U
#define MAX_ROOTS 64U
#define MAX_CASES 256U
#define WITNESS_DELTA_BITS 40U
#define WITNESS_BETA_BITS 24U

#define FLAG_CAVITATION 1U
#define FLAG_MACH 2U
#define FLAG_DISCHARGE 4U
#define FLAG_EXTRACTION 8U
#define FLAG_INTERIOR_CAV 16U
#define ALL_FLAGS_MASK 31U

static _Noreturn void fail(const char *msg)
{
    fprintf(stderr, "rejected: %s\n", msg);
    exit(1);
}

static void require(bool ok, const char *msg)
{
    if (!ok) {
        fail(msg);
    }
}

/* ==================== FIPS 180-4 SHA-256 (streaming, zero heap) ==================== */

typedef struct {
    uint32_t state[8];
    uint64_t total_len;
    uint8_t buf[64];
    size_t buf_len;
} Sha256Ctx;

static const uint32_t SHA256_K[64] = {
    0x428a2f98U, 0x71374491U, 0xb5c0fbcfU, 0xe9b5dba5U,
    0x3956c25bU, 0x59f111f1U, 0x923f82a4U, 0xab1c5ed5U,
    0xd807aa98U, 0x12835b01U, 0x243185beU, 0x550c7dc3U,
    0x72be5d74U, 0x80deb1feU, 0x9bdc06a7U, 0xc19bf174U,
    0xe49b69c1U, 0xefbe4786U, 0x0fc19dc6U, 0x240ca1ccU,
    0x2de92c6fU, 0x4a7484aaU, 0x5cb0a9dcU, 0x76f988daU,
    0x983e5152U, 0xa831c66dU, 0xb00327c8U, 0xbf597fc7U,
    0xc6e00bf3U, 0xd5a79147U, 0x06ca6351U, 0x14292967U,
    0x27b70a85U, 0x2e1b2138U, 0x4d2c6dfcU, 0x53380d13U,
    0x650a7354U, 0x766a0abbU, 0x81c2c92eU, 0x92722c85U,
    0xa2bfe8a1U, 0xa81a664bU, 0xc24b8b70U, 0xc76c51a3U,
    0xd192e819U, 0xd6990624U, 0xf40e3585U, 0x106aa070U,
    0x19a4c116U, 0x1e376c08U, 0x2748774cU, 0x34b0bcb5U,
    0x391c0cb3U, 0x4ed8aa4aU, 0x5b9cca4fU, 0x682e6ff3U,
    0x748f82eeU, 0x78a5636fU, 0x84c87814U, 0x8cc70208U,
    0x90befffaU, 0xa4506cebU, 0xbef9a3f7U, 0xc67178f2U
};

static uint32_t rotr32(uint32_t x, unsigned n)
{
    return (x >> n) | (x << (32U - n));
}

static void sha256_compress(Sha256Ctx *ctx, const uint8_t block[64])
{
    uint32_t w[64];
    for (unsigned i = 0; i < 16U; ++i) {
        w[i] = ((uint32_t)block[4U * i] << 24)
             | ((uint32_t)block[4U * i + 1U] << 16)
             | ((uint32_t)block[4U * i + 2U] << 8)
             | ((uint32_t)block[4U * i + 3U]);
    }
    for (unsigned i = 16U; i < 64U; ++i) {
        uint32_t s0 = rotr32(w[i - 15U], 7U) ^ rotr32(w[i - 15U], 18U) ^ (w[i - 15U] >> 3);
        uint32_t s1 = rotr32(w[i - 2U], 17U) ^ rotr32(w[i - 2U], 19U) ^ (w[i - 2U] >> 10);
        w[i] = w[i - 16U] + s0 + w[i - 7U] + s1;
    }
    uint32_t a = ctx->state[0], b = ctx->state[1], c = ctx->state[2], d = ctx->state[3];
    uint32_t e = ctx->state[4], f = ctx->state[5], g = ctx->state[6], h = ctx->state[7];
    for (unsigned i = 0; i < 64U; ++i) {
        uint32_t S1 = rotr32(e, 6U) ^ rotr32(e, 11U) ^ rotr32(e, 25U);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t t1 = h + S1 + ch + SHA256_K[i] + w[i];
        uint32_t S0 = rotr32(a, 2U) ^ rotr32(a, 13U) ^ rotr32(a, 22U);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + maj;
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    ctx->state[0] += a; ctx->state[1] += b; ctx->state[2] += c; ctx->state[3] += d;
    ctx->state[4] += e; ctx->state[5] += f; ctx->state[6] += g; ctx->state[7] += h;
}

static void sha256_init(Sha256Ctx *ctx)
{
    ctx->state[0] = 0x6a09e667U; ctx->state[1] = 0xbb67ae85U;
    ctx->state[2] = 0x3c6ef372U; ctx->state[3] = 0xa54ff53aU;
    ctx->state[4] = 0x510e527fU; ctx->state[5] = 0x9b05688cU;
    ctx->state[6] = 0x1f83d9abU; ctx->state[7] = 0x5be0cd19U;
    ctx->total_len = 0;
    ctx->buf_len = 0;
}

static void sha256_update(Sha256Ctx *ctx, const uint8_t *data, size_t len)
{
    ctx->total_len += (uint64_t)len;
    size_t i = 0;
    if (ctx->buf_len > 0) {
        while (i < len && ctx->buf_len < 64U) {
            ctx->buf[ctx->buf_len++] = data[i++];
        }
        if (ctx->buf_len == 64U) {
            sha256_compress(ctx, ctx->buf);
            ctx->buf_len = 0;
        }
    }
    while (i + 64U <= len) {
        sha256_compress(ctx, data + i);
        i += 64U;
    }
    while (i < len) {
        ctx->buf[ctx->buf_len++] = data[i++];
    }
}

static void sha256_final_hex(Sha256Ctx *ctx, char hex_out[65])
{
    static const char HEX[] = "0123456789abcdef";
    uint64_t bit_len = ctx->total_len * 8U;
    ctx->buf[ctx->buf_len++] = 0x80U;
    if (ctx->buf_len > 56U) {
        while (ctx->buf_len < 64U) {
            ctx->buf[ctx->buf_len++] = 0U;
        }
        sha256_compress(ctx, ctx->buf);
        ctx->buf_len = 0;
    }
    while (ctx->buf_len < 56U) {
        ctx->buf[ctx->buf_len++] = 0U;
    }
    for (int i = 7; i >= 0; --i) {
        ctx->buf[ctx->buf_len++] = (uint8_t)((bit_len >> (unsigned)(i * 8)) & 0xffU);
    }
    sha256_compress(ctx, ctx->buf);
    for (unsigned i = 0; i < 8U; ++i) {
        for (int b = 7; b >= 0; --b) {
            hex_out[i * 8U + (unsigned)(7 - b)] = HEX[(ctx->state[i] >> (unsigned)(b * 4)) & 0xfU];
        }
    }
    hex_out[64] = '\0';
}

/* ==================== 1536-bit Unsigned BigU (stack-only) ==================== */

typedef struct {
    uint16_t len;
    uint32_t w[BIGU_LIMBS];
} BigU;

static void bigu_trim(BigU *a)
{
    while (a->len > 0 && a->w[a->len - 1U] == 0U) {
        --a->len;
    }
}

static BigU bigu_zero(void)
{
    BigU z;
    z.len = 0;
    memset(z.w, 0, sizeof(z.w));
    return z;
}

static BigU bigu_from_u64(uint64_t v)
{
    BigU r = bigu_zero();
    if (v != 0U) {
        r.w[0] = (uint32_t)(v & 0xffffffffU);
        r.len = 1;
        uint32_t hi = (uint32_t)(v >> 32);
        if (hi != 0U) {
            r.w[1] = hi;
            r.len = 2;
        }
    }
    return r;
}

static bool bigu_is_zero(const BigU *a)
{
    return a->len == 0;
}

static bool bigu_is_one(const BigU *a)
{
    return a->len == 1 && a->w[0] == 1U;
}

static int bigu_cmp(const BigU *a, const BigU *b)
{
    if (a->len != b->len) {
        return (a->len < b->len) ? -1 : 1;
    }
    for (uint16_t i = a->len; i > 0; --i) {
        uint32_t av = a->w[i - 1U];
        uint32_t bv = b->w[i - 1U];
        if (av != bv) {
            return (av < bv) ? -1 : 1;
        }
    }
    return 0;
}

static unsigned bigu_bitlen(const BigU *a)
{
    if (a->len == 0) {
        return 0U;
    }
    uint32_t top = a->w[a->len - 1U];
    unsigned bits = (unsigned)(a->len - 1U) * 32U;
    while (top != 0U) {
        ++bits;
        top >>= 1;
    }
    return bits;
}

static unsigned bigu_get_bit(const BigU *a, unsigned bit)
{
    unsigned limb = bit / 32U;
    if (limb >= a->len) {
        return 0U;
    }
    return (a->w[limb] >> (bit % 32U)) & 1U;
}

static void bigu_set_bit(BigU *a, unsigned bit)
{
    unsigned limb = bit / 32U;
    require(limb < BIGU_LIMBS, "BigU bit overflow");
    while (a->len <= limb) {
        a->w[a->len++] = 0U;
    }
    a->w[limb] |= (uint32_t)1U << (bit % 32U);
}

static BigU bigu_add(const BigU *a, const BigU *b)
{
    BigU r = bigu_zero();
    uint16_t n = (a->len > b->len) ? a->len : b->len;
    uint64_t carry = 0U;
    for (uint16_t i = 0; i < n; ++i) {
        uint64_t av = (i < a->len) ? (uint64_t)a->w[i] : 0U;
        uint64_t bv = (i < b->len) ? (uint64_t)b->w[i] : 0U;
        uint64_t sum = av + bv + carry;
        r.w[i] = (uint32_t)(sum & 0xffffffffU);
        carry = sum >> 32;
    }
    if (carry != 0U) {
        require(n < BIGU_LIMBS, "BigU add overflow");
        r.w[n] = (uint32_t)carry;
        r.len = (uint16_t)(n + 1U);
    } else {
        r.len = n;
    }
    bigu_trim(&r);
    return r;
}

static BigU bigu_add_u32(const BigU *a, uint32_t b)
{
    BigU bb = bigu_from_u64(b);
    return bigu_add(a, &bb);
}

static BigU bigu_sub(const BigU *a, const BigU *b)
{
    require(bigu_cmp(a, b) >= 0, "BigU sub underflow");
    BigU r = bigu_zero();
    uint64_t borrow = 0U;
    for (uint16_t i = 0; i < a->len; ++i) {
        uint64_t av = (uint64_t)a->w[i];
        uint64_t bv = ((i < b->len) ? (uint64_t)b->w[i] : 0U) + borrow;
        if (av >= bv) {
            r.w[i] = (uint32_t)(av - bv);
            borrow = 0U;
        } else {
            r.w[i] = (uint32_t)((((uint64_t)1U << 32) + av) - bv);
            borrow = 1U;
        }
    }
    require(borrow == 0U, "BigU sub final borrow");
    r.len = a->len;
    bigu_trim(&r);
    return r;
}

static BigU bigu_mul(const BigU *a, const BigU *b)
{
    BigU r = bigu_zero();
    if (a->len == 0 || b->len == 0) {
        return r;
    }
    require((unsigned)a->len + (unsigned)b->len <= BIGU_LIMBS + 1U, "BigU mul capacity");
    for (uint16_t i = 0; i < a->len; ++i) {
        uint64_t av = (uint64_t)a->w[i];
        uint64_t carry = 0U;
        for (uint16_t j = 0; j < b->len; ++j) {
            unsigned idx = (unsigned)i + (unsigned)j;
            uint64_t cur = (idx < BIGU_LIMBS) ? (uint64_t)r.w[idx] : 0U;
            uint64_t prod = av * (uint64_t)b->w[j] + cur + carry;
            require(idx < BIGU_LIMBS, "BigU mul overflow");
            r.w[idx] = (uint32_t)(prod & 0xffffffffU);
            carry = prod >> 32;
        }
        unsigned idx_end = (unsigned)i + (unsigned)b->len;
        while (carry != 0U) {
            require(idx_end < BIGU_LIMBS, "BigU mul carry overflow");
            uint64_t sum = (uint64_t)r.w[idx_end] + carry;
            r.w[idx_end] = (uint32_t)(sum & 0xffffffffU);
            carry = sum >> 32;
            ++idx_end;
        }
    }
    unsigned maxl = (unsigned)a->len + (unsigned)b->len;
    if (maxl > BIGU_LIMBS) {
        maxl = BIGU_LIMBS;
    }
    r.len = (uint16_t)maxl;
    bigu_trim(&r);
    return r;
}

static BigU bigu_sq(const BigU *a)
{
    return bigu_mul(a, a);
}

static BigU bigu_shl_bits(const BigU *a, unsigned shift)
{
    if (a->len == 0 || shift == 0U) {
        return *a;
    }
    unsigned word_shift = shift / 32U;
    unsigned bit_shift = shift % 32U;
    BigU r = bigu_zero();
    uint32_t carry = 0U;
    for (uint16_t i = 0; i < a->len; ++i) {
        unsigned dst = (unsigned)i + word_shift;
        require(dst < BIGU_LIMBS, "BigU shl overflow");
        uint32_t v = a->w[i];
        if (bit_shift == 0U) {
            r.w[dst] = v;
        } else {
            r.w[dst] = (v << bit_shift) | carry;
            carry = v >> (32U - bit_shift);
        }
    }
    unsigned end = (unsigned)a->len + word_shift;
    if (carry != 0U) {
        require(end < BIGU_LIMBS, "BigU shl carry overflow");
        r.w[end] = carry;
        ++end;
    }
    r.len = (uint16_t)end;
    bigu_trim(&r);
    return r;
}

static void bigu_shl1_add_bit(BigU *a, unsigned bit)
{
    uint32_t carry = bit & 1U;
    for (uint16_t i = 0; i < a->len; ++i) {
        uint32_t next_carry = a->w[i] >> 31;
        a->w[i] = (a->w[i] << 1) | carry;
        carry = next_carry;
    }
    if (carry != 0U) {
        require(a->len < BIGU_LIMBS, "BigU shl1 overflow");
        a->w[a->len++] = carry;
    }
}

static void bigu_divmod(const BigU *a, const BigU *b, BigU *q_out, BigU *r_out)
{
    require(!bigu_is_zero(b), "BigU division by zero");
    BigU q = bigu_zero();
    BigU r = bigu_zero();
    int cmp = bigu_cmp(a, b);
    if (cmp < 0) {
        r = *a;
    } else if (cmp == 0) {
        q = bigu_from_u64(1U);
    } else {
        unsigned nbits = bigu_bitlen(a);
        for (unsigned k = nbits; k > 0U; --k) {
            unsigned bit_idx = k - 1U;
            bigu_shl1_add_bit(&r, bigu_get_bit(a, bit_idx));
            if (bigu_cmp(&r, b) >= 0) {
                r = bigu_sub(&r, b);
                bigu_set_bit(&q, bit_idx);
            }
        }
        bigu_trim(&q);
        bigu_trim(&r);
    }
    if (q_out != NULL) {
        *q_out = q;
    }
    if (r_out != NULL) {
        *r_out = r;
    }
}

static uint32_t bigu_divmod_u32(BigU *a, uint32_t d)
{
    require(d > 0U, "BigU u32 div by zero");
    uint64_t rem = 0U;
    for (uint16_t i = a->len; i > 0; --i) {
        uint64_t cur = (rem << 32) | (uint64_t)a->w[i - 1U];
        a->w[i - 1U] = (uint32_t)(cur / d);
        rem = cur % d;
    }
    bigu_trim(a);
    return (uint32_t)rem;
}

static BigU bigu_gcd(BigU a, BigU b)
{
    while (!bigu_is_zero(&b)) {
        BigU rem;
        bigu_divmod(&a, &b, NULL, &rem);
        a = b;
        b = rem;
    }
    return a;
}

/* Exact restoring integer square root: returns floor(sqrt(x)). */
static BigU bigu_isqrt(const BigU *x)
{
    if (bigu_is_zero(x)) {
        return bigu_zero();
    }
    unsigned nbits = bigu_bitlen(x);
    unsigned pairs = (nbits + 1U) / 2U;
    BigU rem = bigu_zero();
    BigU root = bigu_zero();
    for (unsigned p = pairs; p > 0U; --p) {
        unsigned shift = 2U * (p - 1U);
        unsigned b1 = bigu_get_bit(x, shift + 1U);
        unsigned b0 = bigu_get_bit(x, shift);
        bigu_shl1_add_bit(&rem, b1);
        bigu_shl1_add_bit(&rem, b0);
        BigU cand = bigu_shl_bits(&root, 2U);
        cand = bigu_add_u32(&cand, 1U);
        if (bigu_cmp(&rem, &cand) >= 0) {
            rem = bigu_sub(&rem, &cand);
            bigu_shl1_add_bit(&root, 1U);
        } else {
            bigu_shl1_add_bit(&root, 0U);
        }
    }
    /* Self-check exact floor(sqrt(x)) invariant: root^2 <= x < (root+1)^2. */
    BigU r2 = bigu_sq(&root);
    BigU r1 = bigu_add_u32(&root, 1U);
    BigU r1_2 = bigu_sq(&r1);
    require(bigu_cmp(&r2, x) <= 0 && bigu_cmp(x, &r1_2) < 0, "isqrt self-check failed");
    return root;
}

static BigU bigu_parse_dec(const char *s, size_t len)
{
    require(len >= 1U && len <= 460U, "decimal length invalid");
    if (len > 1U && s[0] == '0') {
        fail("leading zero in decimal");
    }
    BigU val = bigu_zero();
    BigU ten = bigu_from_u64(10U);
    for (size_t i = 0; i < len; ++i) {
        require(s[i] >= '0' && s[i] <= '9', "non-digit in decimal");
        val = bigu_mul(&val, &ten);
        val = bigu_add_u32(&val, (uint32_t)(s[i] - '0'));
    }
    return val;
}

static size_t bigu_to_dec(const BigU *a, char *out, size_t cap)
{
    require(cap >= 2U, "decimal buffer too small");
    if (bigu_is_zero(a)) {
        out[0] = '0';
        out[1] = '\0';
        return 1U;
    }
    uint32_t chunks[60];
    size_t nchunks = 0U;
    BigU tmp = *a;
    while (!bigu_is_zero(&tmp)) {
        require(nchunks < 60U, "decimal chunk overflow");
        chunks[nchunks++] = bigu_divmod_u32(&tmp, 1000000000U);
    }
    size_t pos = 0U;
    int w = snprintf(out + pos, cap - pos, "%u", chunks[nchunks - 1U]);
    require(w > 0 && (size_t)w < cap - pos, "decimal format overflow");
    pos += (size_t)w;
    for (size_t k = nchunks - 1U; k > 0U; --k) {
        w = snprintf(out + pos, cap - pos, "%09u", chunks[k - 1U]);
        require(w == 9 && pos + 9U < cap, "decimal chunk format overflow");
        pos += 9U;
    }
    out[pos] = '\0';
    return pos;
}

/* ==================== Exact Reduced Signed Rational BigQ ==================== */

typedef struct {
    bool neg;
    BigU n;
    BigU d;
} BigQ;

static BigQ q_reduce(bool neg, BigU n, BigU d)
{
    require(!bigu_is_zero(&d), "rational zero denominator");
    BigQ r;
    if (bigu_is_zero(&n)) {
        r.neg = false;
        r.n = bigu_zero();
        r.d = bigu_from_u64(1U);
        return r;
    }
    BigU g = bigu_gcd(n, d);
    if (!bigu_is_one(&g)) {
        BigU rn, rd;
        bigu_divmod(&n, &g, &rn, NULL);
        bigu_divmod(&d, &g, &rd, NULL);
        n = rn;
        d = rd;
    }
    r.neg = neg;
    r.n = n;
    r.d = d;
    return r;
}

static BigQ q_zero(void)
{
    BigQ r;
    r.neg = false;
    r.n = bigu_zero();
    r.d = bigu_from_u64(1U);
    return r;
}

static BigQ q_from_u64(uint64_t n, uint64_t d)
{
    return q_reduce(false, bigu_from_u64(n), bigu_from_u64(d));
}

static BigQ q_neg(BigQ a)
{
    if (!bigu_is_zero(&a.n)) {
        a.neg = !a.neg;
    }
    return a;
}

static bool q_is_zero(const BigQ *a)
{
    return bigu_is_zero(&a->n);
}

static bool q_is_pos(const BigQ *a)
{
    return !a->neg && !bigu_is_zero(&a->n);
}

static bool q_is_neg(const BigQ *a)
{
    return a->neg && !bigu_is_zero(&a->n);
}

static bool q_is_nonneg(const BigQ *a)
{
    return !a->neg;
}

static int q_cmp(const BigQ *a, const BigQ *b)
{
    bool az = bigu_is_zero(&a->n);
    bool bz = bigu_is_zero(&b->n);
    if (az && bz) {
        return 0;
    }
    if (a->neg != b->neg) {
        return a->neg ? -1 : 1;
    }
    BigU lhs = bigu_mul(&a->n, &b->d);
    BigU rhs = bigu_mul(&b->n, &a->d);
    int c = bigu_cmp(&lhs, &rhs);
    return a->neg ? -c : c;
}

static bool q_eq(const BigQ *a, const BigQ *b)
{
    return a->neg == b->neg && bigu_cmp(&a->n, &b->n) == 0 && bigu_cmp(&a->d, &b->d) == 0;
}

static BigQ q_add(const BigQ *a, const BigQ *b)
{
    if (q_is_zero(a)) {
        return *b;
    }
    if (q_is_zero(b)) {
        return *a;
    }
    BigU g = bigu_gcd(a->d, b->d);
    BigU ad_g, bd_g;
    bigu_divmod(&a->d, &g, &ad_g, NULL);
    bigu_divmod(&b->d, &g, &bd_g, NULL);
    BigU t1 = bigu_mul(&a->n, &bd_g);
    BigU t2 = bigu_mul(&b->n, &ad_g);
    BigU den = bigu_mul(&ad_g, &b->d);
    if (a->neg == b->neg) {
        BigU num = bigu_add(&t1, &t2);
        return q_reduce(a->neg, num, den);
    }
    int c = bigu_cmp(&t1, &t2);
    if (c == 0) {
        return q_zero();
    }
    if (c > 0) {
        BigU num = bigu_sub(&t1, &t2);
        return q_reduce(a->neg, num, den);
    }
    BigU num = bigu_sub(&t2, &t1);
    return q_reduce(b->neg, num, den);
}

static BigQ q_sub(const BigQ *a, const BigQ *b)
{
    BigQ nb = q_neg(*b);
    return q_add(a, &nb);
}

static BigQ q_mul(const BigQ *a, const BigQ *b)
{
    if (q_is_zero(a) || q_is_zero(b)) {
        return q_zero();
    }
    BigU g1 = bigu_gcd(a->n, b->d);
    BigU g2 = bigu_gcd(b->n, a->d);
    BigU an, bd, bn, ad;
    bigu_divmod(&a->n, &g1, &an, NULL);
    bigu_divmod(&b->d, &g1, &bd, NULL);
    bigu_divmod(&b->n, &g2, &bn, NULL);
    bigu_divmod(&a->d, &g2, &ad, NULL);
    BigQ r;
    r.neg = (a->neg != b->neg);
    r.n = bigu_mul(&an, &bn);
    r.d = bigu_mul(&ad, &bd);
    return r;
}

static BigQ q_div(const BigQ *a, const BigQ *b)
{
    require(!q_is_zero(b), "rational division by zero");
    BigQ inv;
    inv.neg = b->neg;
    inv.n = b->d;
    inv.d = b->n;
    return q_mul(a, &inv);
}

static BigQ q_sq(const BigQ *a)
{
    BigQ r;
    r.neg = false;
    r.n = bigu_sq(&a->n);
    r.d = bigu_sq(&a->d);
    return r;
}

static BigQ q_parse(const char *tok)
{
    const char *slash = strchr(tok, '/');
    require(slash != NULL && strchr(slash + 1, '/') == NULL, "malformed rational token");
    bool neg = false;
    const char *num_start = tok;
    if (*num_start == '-') {
        neg = true;
        ++num_start;
    }
    size_t num_len = (size_t)(slash - num_start);
    size_t den_len = strlen(slash + 1);
    BigU n = bigu_parse_dec(num_start, num_len);
    BigU d = bigu_parse_dec(slash + 1, den_len);
    require(!bigu_is_zero(&d), "zero denominator");
    require(!(neg && bigu_is_zero(&n)), "negative zero forbidden");
    BigU g = bigu_gcd(n, d);
    require(bigu_is_one(&g), "unreduced rational");
    BigQ r;
    r.neg = neg;
    r.n = n;
    r.d = d;
    return r;
}

static size_t q_format(const BigQ *a, char *buf, size_t cap)
{
    size_t pos = 0U;
    if (a->neg) {
        require(pos + 1U < cap, "q_format overflow");
        buf[pos++] = '-';
    }
    pos += bigu_to_dec(&a->n, buf + pos, cap - pos);
    require(pos + 2U < cap, "q_format slash overflow");
    buf[pos++] = '/';
    pos += bigu_to_dec(&a->d, buf + pos, cap - pos);
    return pos;
}

/* ==================== Strict isqrt Bracket & Exact Intervals ==================== */

typedef struct {
    BigQ lo;
    BigQ hi;
    bool exact_square;
} SqrtBracket;

typedef struct {
    BigQ lo;
    BigQ hi;
} IV;

typedef struct {
    BigQ lo;
    BigQ hi;
    bool exact_lo;
    bool exact_hi;
} SqrtIV;

static IV iv_make(BigQ lo, BigQ hi)
{
    require(q_cmp(&lo, &hi) <= 0, "inverted interval");
    IV r;
    r.lo = lo;
    r.hi = hi;
    return r;
}

static IV iv_sub(IV a, IV b)
{
    return iv_make(q_sub(&a.lo, &b.hi), q_sub(&a.hi, &b.lo));
}

static IV iv_mul_nonneg(IV a, IV b)
{
    require(q_is_nonneg(&a.lo) && q_is_nonneg(&b.lo), "expected nonnegative intervals");
    return iv_make(q_mul(&a.lo, &b.lo), q_mul(&a.hi, &b.hi));
}

static IV iv_div_pos(IV a, IV b)
{
    require(q_is_nonneg(&a.lo) && q_is_pos(&b.lo), "expected nonnegative num and positive den");
    return iv_make(q_div(&a.lo, &b.hi), q_div(&a.hi, &b.lo));
}

static SqrtBracket sqrt_bracket(BigQ z, unsigned bits)
{
    require(bits >= MIN_BITS && bits <= MAX_BITS, "invalid bits scale");
    require(q_is_nonneg(&z), "negative radicand");

    BigU rp = bigu_isqrt(&z.n);
    BigU rq = bigu_isqrt(&z.d);
    BigU rp2 = bigu_sq(&rp);
    BigU rq2 = bigu_sq(&rq);
    if (bigu_cmp(&rp2, &z.n) == 0 && bigu_cmp(&rq2, &z.d) == 0) {
        BigQ root = q_reduce(false, rp, rq);
        BigQ rsq = q_sq(&root);
        require(q_eq(&rsq, &z), "exact square self-check failed");
        SqrtBracket br;
        br.lo = root;
        br.hi = root;
        br.exact_square = true;
        return br;
    }

    BigU scaled_p = bigu_shl_bits(&z.n, 2U * bits);
    BigU q_floor;
    bigu_divmod(&scaled_p, &z.d, &q_floor, NULL);
    BigU n = bigu_isqrt(&q_floor);
    BigU n1 = bigu_add_u32(&n, 1U);

    BigU n2 = bigu_sq(&n);
    BigU n1_2 = bigu_sq(&n1);
    BigU lhs = bigu_mul(&z.d, &n2);
    BigU rhs = bigu_mul(&z.d, &n1_2);
    require(bigu_cmp(&lhs, &scaled_p) < 0 && bigu_cmp(&scaled_p, &rhs) < 0,
            "strict square-root bracket inequality failed");

    BigU one_u = bigu_from_u64(1U);
    BigU scale = bigu_shl_bits(&one_u, bits);
    BigQ lo = q_reduce(false, n, scale);
    BigQ hi = q_reduce(false, n1, scale);
    BigQ lo2 = q_sq(&lo);
    BigQ hi2 = q_sq(&hi);
    require(q_cmp(&lo2, &z) < 0 && q_cmp(&z, &hi2) < 0, "strict rational endpoint square check failed");

    SqrtBracket br;
    br.lo = lo;
    br.hi = hi;
    br.exact_square = false;
    return br;
}

static SqrtIV iv_sqrt(IV x, unsigned bits)
{
    require(q_is_nonneg(&x.lo), "negative interval radicand");
    SqrtBracket b_lo = sqrt_bracket(x.lo, bits);
    SqrtBracket b_hi = q_eq(&x.lo, &x.hi) ? b_lo : sqrt_bracket(x.hi, bits);
    require(q_cmp(&b_lo.lo, &b_hi.hi) <= 0, "sqrt interval inversion");
    BigQ l2 = q_sq(&b_lo.lo);
    BigQ h2 = q_sq(&b_hi.hi);
    require(q_cmp(&l2, &x.lo) <= 0 && q_cmp(&x.hi, &h2) <= 0, "sqrt containment failed");
    SqrtIV r;
    r.lo = b_lo.lo;
    r.hi = b_hi.hi;
    r.exact_lo = b_lo.exact_square;
    r.exact_hi = b_hi.exact_square;
    return r;
}

/* ==================== Input / Output Buffers & Streaming ==================== */

static uint8_t G_IN_BUF[MAX_BYTES + 2U];
static uint8_t G_CERT_BUF[MAX_BYTES + 2U];
static uint8_t G_GEN_BUF[MAX_BYTES + 2U];

typedef struct {
    const uint8_t *data;
    size_t len;
    size_t pos;
} Reader;

static size_t read_all_file(const char *path, uint8_t *buf, size_t max_len)
{
    FILE *fp = (strcmp(path, "-") == 0) ? stdin : fopen(path, "rb");
    require(fp != NULL, "failed to open file");
    size_t total = 0U;
    for (;;) {
        size_t space = (max_len + 1U) - total;
        if (space == 0U) {
            break;
        }
        size_t got = fread(buf + total, 1U, space, fp);
        total += got;
        if (got == 0U) {
            break;
        }
    }
    bool err = ferror(fp) != 0;
    if (fp != stdin) {
        if (fclose(fp) != 0) {
            err = true;
        }
    }
    require(!err, "file read error");
    require(total > 0U && total <= max_len, "invalid file size");
    buf[total] = '\0';
    return total;
}

static size_t reader_next_line(Reader *r, char *line, size_t cap)
{
    size_t len = 0U;
    while (r->pos < r->len) {
        uint8_t ch = r->data[r->pos++];
        if (ch == '\n') {
            line[len] = '\0';
            return len;
        }
        require(ch != '\r' && ch >= 0x20U && ch <= 0x7eU, "invalid ASCII byte in line");
        require(len + 1U < cap, "line too long");
        line[len++] = (char)ch;
    }
    fail("unexpected EOF before LF");
}

static unsigned split_tokens(char *line, char *toks[], unsigned max_toks)
{
    unsigned count = 0U;
    char *p = line;
    require(*p != '\0' && *p != ' ', "empty or leading-space line");
    for (;;) {
        require(count < max_toks, "too many tokens on line");
        toks[count++] = p;
        while (*p != '\0' && *p != ' ') {
            ++p;
        }
        if (*p == '\0') {
            break;
        }
        *p++ = '\0';
        require(*p != '\0' && *p != ' ', "repeated or trailing space");
    }
    return count;
}

static void check_label(const char *s)
{
    size_t n = strlen(s);
    require(n >= 1U && n <= 64U, "label length invalid");
    for (size_t i = 0; i < n; ++i) {
        char c = s[i];
        bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
               || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == '-';
        require(ok, "invalid character in label");
    }
}

static unsigned parse_uint_range(const char *s, unsigned lo, unsigned hi)
{
    size_t n = strlen(s);
    require(n >= 1U && n <= 9U, "uint length invalid");
    if (n > 1U && s[0] == '0') {
        fail("leading zero in uint");
    }
    unsigned val = 0U;
    for (size_t i = 0; i < n; ++i) {
        require(s[i] >= '0' && s[i] <= '9', "non-digit in uint");
        val = val * 10U + (unsigned)(s[i] - '0');
    }
    require(val >= lo && val <= hi, "uint out of range");
    return val;
}

typedef struct {
    uint8_t *buf;
    size_t cap;
    size_t len;
} OutBuf;

static void out_str(OutBuf *o, const char *s)
{
    size_t n = strlen(s);
    require(o->len + n <= o->cap, "output buffer overflow");
    memcpy(o->buf + o->len, s, n);
    o->len += n;
}

static void out_char(OutBuf *o, char c)
{
    require(o->len + 1U <= o->cap, "output buffer overflow");
    o->buf[o->len++] = (uint8_t)c;
}

static void out_q(OutBuf *o, const BigQ *q)
{
    char tmp[1024];
    size_t n = q_format(q, tmp, sizeof(tmp));
    require(o->len + n <= o->cap, "output buffer overflow");
    memcpy(o->buf + o->len, tmp, n);
    o->len += n;
}

static void out_uint(OutBuf *o, unsigned v)
{
    char tmp[32];
    int n = snprintf(tmp, sizeof(tmp), "%u", v);
    require(n > 0 && (size_t)n < sizeof(tmp), "uint format error");
    out_str(o, tmp);
}

static void out_iv_line(OutBuf *o, const char *tag, const IV *iv)
{
    out_str(o, tag);
    out_char(o, ' ');
    out_q(o, &iv->lo);
    out_char(o, ' ');
    out_q(o, &iv->hi);
    out_char(o, '\n');
}

static void out_siv_line(OutBuf *o, const char *tag, const SqrtIV *siv)
{
    out_str(o, tag);
    out_char(o, ' ');
    out_q(o, &siv->lo);
    out_char(o, ' ');
    out_q(o, &siv->hi);
    out_char(o, ' ');
    out_char(o, siv->exact_lo ? '1' : '0');
    out_char(o, ' ');
    out_char(o, siv->exact_hi ? '1' : '0');
    out_char(o, '\n');
}

/* ==================== Suite Data Structures (static, zero heap) ==================== */

typedef struct {
    char label[65];
    BigQ z;
} RootSpec;

typedef struct {
    char case_id[65];
    char kind_tag[65];
    IV beta, rho, p1, pv, dp_perm, zeta_c, k_f, alpha, a_sound_sq;
    BigQ mach_max, v_ref, alpha_cap;
} CaseSpec;

static RootSpec G_ROOTS[MAX_ROOTS];
static CaseSpec G_CASES[MAX_CASES];

typedef struct {
    unsigned bits;
    unsigned n_roots;
    unsigned n_cases;
} SuiteMeta;

static IV parse_iv_row(Reader *r, const char *expected_tag)
{
    char line[4096];
    char *toks[8];
    reader_next_line(r, line, sizeof(line));
    unsigned nt = split_tokens(line, toks, 8U);
    require(nt == 3U && strcmp(toks[0], expected_tag) == 0, "malformed interval input row");
    return iv_make(q_parse(toks[1]), q_parse(toks[2]));
}

static BigQ parse_q_row(Reader *r, const char *expected_tag)
{
    char line[4096];
    char *toks[8];
    reader_next_line(r, line, sizeof(line));
    unsigned nt = split_tokens(line, toks, 8U);
    require(nt == 2U && strcmp(toks[0], expected_tag) == 0, "malformed scalar input row");
    return q_parse(toks[1]);
}

static SuiteMeta parse_suite_input(const uint8_t *data, size_t len)
{
    Reader r = { data, len, 0U };
    char line[4096];
    char *toks[8];
    BigQ one = q_from_u64(1U, 1U);

    reader_next_line(&r, line, sizeof(line));
    require(strcmp(line, "VENTURI_SQRT_IN 1") == 0, "invalid input header");

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 8U) == 2U && strcmp(toks[0], "bits") == 0, "malformed bits row");
    unsigned bits = parse_uint_range(toks[1], MIN_BITS, MAX_BITS);

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 8U) == 2U && strcmp(toks[0], "roots") == 0, "malformed roots row");
    unsigned n_roots = parse_uint_range(toks[1], 1U, MAX_ROOTS);
    for (unsigned i = 0; i < n_roots; ++i) {
        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 8U) == 3U && strcmp(toks[0], "root") == 0, "malformed root row");
        check_label(toks[1]);
        strcpy(G_ROOTS[i].label, toks[1]);
        G_ROOTS[i].z = q_parse(toks[2]);
        require(q_is_nonneg(&G_ROOTS[i].z), "negative root radicand");
    }

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 8U) == 2U && strcmp(toks[0], "cases") == 0, "malformed cases row");
    unsigned n_cases = parse_uint_range(toks[1], 1U, MAX_CASES);
    for (unsigned i = 0; i < n_cases; ++i) {
        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 8U) == 3U && strcmp(toks[0], "case") == 0, "malformed case row");
        check_label(toks[1]);
        check_label(toks[2]);
        CaseSpec *c = &G_CASES[i];
        strcpy(c->case_id, toks[1]);
        strcpy(c->kind_tag, toks[2]);
        c->beta = parse_iv_row(&r, "beta");
        c->rho = parse_iv_row(&r, "rho");
        c->p1 = parse_iv_row(&r, "P1");
        c->pv = parse_iv_row(&r, "Pv");
        c->dp_perm = parse_iv_row(&r, "dp_perm");
        c->zeta_c = parse_iv_row(&r, "zeta_c");
        c->k_f = parse_iv_row(&r, "K_f");
        c->alpha = parse_iv_row(&r, "alpha");
        c->a_sound_sq = parse_iv_row(&r, "a_sound_sq");
        c->mach_max = parse_q_row(&r, "mach_max");
        c->v_ref = parse_q_row(&r, "v_ref");
        c->alpha_cap = parse_q_row(&r, "alpha_cap");

        require(q_is_pos(&c->beta.lo) && q_cmp(&c->beta.hi, &one) < 0, "beta must lie in (0, 1)");
        require(q_is_pos(&c->rho.lo), "rho must be positive");
        require(q_is_pos(&c->p1.lo), "P1 must be positive");
        require(q_is_nonneg(&c->pv.lo) && q_cmp(&c->pv.hi, &c->p1.lo) < 0, "need 0 <= Pv_hi < P1_lo");
        require(q_is_pos(&c->dp_perm.lo), "dp_perm must be positive");
        require(q_is_nonneg(&c->zeta_c.lo), "zeta_c must be nonnegative");
        require(q_is_nonneg(&c->k_f.lo), "K_f must be nonnegative");
        require(q_is_nonneg(&c->alpha.lo), "alpha must be nonnegative");
        require(q_is_pos(&c->a_sound_sq.lo), "a_sound_sq must be positive");
        require(q_is_pos(&c->mach_max), "mach_max must be positive");
        require(q_is_pos(&c->v_ref), "v_ref must be positive");
        require(q_is_pos(&c->alpha_cap), "alpha_cap must be positive");
    }
    require(r.pos == r.len, "trailing bytes in suite input");

    SuiteMeta meta = { bits, n_roots, n_cases };
    return meta;
}

static bool case_is_point(const CaseSpec *c)
{
    return q_eq(&c->beta.lo, &c->beta.hi)
        && q_eq(&c->rho.lo, &c->rho.hi)
        && q_eq(&c->p1.lo, &c->p1.hi)
        && q_eq(&c->pv.lo, &c->pv.hi)
        && q_eq(&c->dp_perm.lo, &c->dp_perm.hi)
        && q_eq(&c->zeta_c.lo, &c->zeta_c.hi)
        && q_eq(&c->k_f.lo, &c->k_f.hi)
        && q_eq(&c->alpha.lo, &c->alpha.hi)
        && q_eq(&c->a_sound_sq.lo, &c->a_sound_sq.hi);
}

/* ==================== Venturi Case Enclosure Solver ==================== */

typedef struct {
    bool has_witness;
    BigQ beta_wit;
    BigQ m_cav_wit;
} InteriorWitness;

static InteriorWitness check_interior_cav(const CaseSpec *c)
{
    InteriorWitness none = { false, q_zero(), q_zero() };
    if (q_eq(&c->beta.lo, &c->beta.hi)) {
        return none;
    }
    BigQ zc = c->zeta_c.lo;
    BigQ kf = c->k_f.lo;
    BigQ al = c->alpha.lo;
    BigQ sum_zk = q_add(&zc, &kf);
    BigQ csum = q_add(&sum_zk, &al);
    if (!q_is_pos(&csum)) {
        return none;
    }
    BigQ one = q_from_u64(1U, 1U);
    BigQ two = q_from_u64(2U, 1U);
    BigQ four = q_from_u64(4U, 1U);
    BigQ b_coeff = q_add(&csum, &zc);
    BigQ b2 = q_sq(&b_coeff);
    BigQ four_c = q_mul(&four, &csum);
    BigQ disc = q_add(&b2, &four_c);

    SqrtBracket s_br = sqrt_bracket(disc, WITNESS_DELTA_BITS);
    BigQ num_u = q_sub(&s_br.lo, &b_coeff);
    BigQ u_star_lo = q_div(&num_u, &two);
    BigQ r_cand = q_sub(&one, &u_star_lo);
    if (!(q_is_pos(&r_cand) && q_cmp(&r_cand, &one) < 0)) {
        return none;
    }
    BigQ beta_cand = sqrt_bracket(r_cand, WITNESS_BETA_BITS).lo;
    if (!(q_cmp(&c->beta.lo, &beta_cand) < 0 && q_cmp(&beta_cand, &c->beta.hi) < 0)) {
        return none;
    }

    BigQ rw = q_sq(&beta_cand);
    BigQ rw2 = q_sq(&rw);
    BigQ one_m_rw2 = q_sub(&one, &rw2);
    BigQ kc_w = q_add(&one_m_rw2, &zc);
    BigQ one_m_rw = q_sub(&one, &rw);
    BigQ u2_w = q_sq(&one_m_rw);
    BigQ kt_w = q_add(&u2_w, &csum);
    BigQ subcool = q_sub(&c->p1.lo, &c->pv.hi);
    BigQ num_drop = q_mul(&kc_w, &c->dp_perm.hi);
    BigQ drop_w = q_div(&num_drop, &kt_w);
    BigQ m_w = q_sub(&subcool, &drop_w);
    if (!q_is_pos(&m_w)) {
        InteriorWitness wit;
        wit.has_witness = true;
        wit.beta_wit = beta_cand;
        wit.m_cav_wit = m_w;
        return wit;
    }
    return none;
}

static void emit_certified_suite(const SuiteMeta *meta, OutBuf *out, char summary_out[256])
{
    out_str(out, "VENTURI_SQRT_CERT 1\nbits ");
    out_uint(out, meta->bits);
    out_str(out, "\nroots ");
    out_uint(out, meta->n_roots);
    out_char(out, '\n');

    unsigned exact_roots = 0U;
    for (unsigned i = 0; i < meta->n_roots; ++i) {
        SqrtBracket br = sqrt_bracket(G_ROOTS[i].z, meta->bits);
        if (br.exact_square) {
            ++exact_roots;
        }
        out_str(out, "root ");
        out_str(out, G_ROOTS[i].label);
        out_char(out, ' ');
        out_q(out, &G_ROOTS[i].z);
        out_char(out, ' ');
        out_q(out, &br.lo);
        out_char(out, ' ');
        out_q(out, &br.hi);
        out_char(out, ' ');
        out_char(out, br.exact_square ? '1' : '0');
        out_char(out, '\n');
    }

    out_str(out, "cases ");
    out_uint(out, meta->n_cases);
    out_char(out, '\n');

    BigQ one = q_from_u64(1U, 1U);
    BigQ two = q_from_u64(2U, 1U);
    unsigned n_safe = 0U, n_viol = 0U, n_unres = 0U, n_icav = 0U;

    for (unsigned i = 0; i < meta->n_cases; ++i) {
        const CaseSpec *c = &G_CASES[i];
        BigQ r_lo = q_sq(&c->beta.lo);
        BigQ r_hi = q_sq(&c->beta.hi);
        BigQ u_lo = q_sub(&one, &r_hi);
        BigQ u_hi = q_sub(&one, &r_lo);

        BigQ u_lo2 = q_sq(&u_lo);
        BigQ u_hi2 = q_sq(&u_hi);
        BigQ t1 = q_add(&c->zeta_c.lo, &u_lo2);
        BigQ t2 = q_add(&c->k_f.lo, &c->alpha.lo);
        BigQ kt_lo = q_add(&t1, &t2);
        BigQ t3 = q_add(&c->zeta_c.hi, &u_hi2);
        BigQ t4 = q_add(&c->k_f.hi, &c->alpha.hi);
        BigQ kt_hi = q_add(&t3, &t4);
        IV k_tot = iv_make(kt_lo, kt_hi);
        require(q_is_pos(&k_tot.lo), "nonpositive K_tot");

        BigQ r_hi2 = q_sq(&r_hi);
        BigQ r_lo2 = q_sq(&r_lo);
        BigQ one_m_rhi2 = q_sub(&one, &r_hi2);
        BigQ one_m_rlo2 = q_sub(&one, &r_lo2);
        IV k_contr = iv_make(q_add(&one_m_rhi2, &c->zeta_c.lo), q_add(&one_m_rlo2, &c->zeta_c.hi));
        require(q_is_pos(&k_contr.lo), "nonpositive K_contr");

        IV q2 = iv_div_pos(c->dp_perm, k_tot);

        BigQ two_q2_lo = q_mul(&two, &q2.lo);
        BigQ two_q2_hi = q_mul(&two, &q2.hi);
        IV v2_sq = iv_make(q_div(&two_q2_lo, &c->rho.hi), q_div(&two_q2_hi, &c->rho.lo));
        SqrtIV v2 = iv_sqrt(v2_sq, meta->bits);

        BigQ v1_num_lo = q_mul(&two, &r_lo2);
        v1_num_lo = q_mul(&v1_num_lo, &c->dp_perm.lo);
        BigQ v1_den_hi = q_mul(&c->rho.hi, &k_tot.hi);
        BigQ v1_num_hi = q_mul(&two, &r_hi2);
        v1_num_hi = q_mul(&v1_num_hi, &c->dp_perm.hi);
        BigQ v1_den_lo = q_mul(&c->rho.lo, &k_tot.lo);
        IV v1_sq = iv_make(q_div(&v1_num_lo, &v1_den_hi), q_div(&v1_num_hi, &v1_den_lo));
        SqrtIV v1 = iv_sqrt(v1_sq, meta->bits);

        BigQ rv2_lo = q_mul(&r_lo, &v2.lo);
        BigQ rv2_hi = q_mul(&r_hi, &v2.hi);
        require(q_cmp(&rv2_lo, &v1.hi) <= 0 && q_cmp(&v1.lo, &rv2_hi) <= 0, "continuity bound mismatch");

        IV contr_drop = iv_mul_nonneg(k_contr, q2);
        IV p2 = iv_sub(c->p1, contr_drop);
        IV m_cav = iv_sub(p2, c->pv);
        IV subcool = iv_make(q_sub(&c->p1.lo, &c->pv.hi), q_sub(&c->p1.hi, &c->pv.lo));
        require(q_is_pos(&subcool.lo), "nonpositive subcooling");

        IV sigma_cav = iv_sub(iv_div_pos(subcool, q2), k_contr);

        BigQ vc_num_lo = q_mul(&two, &subcool.lo);
        BigQ vc_den_hi = q_mul(&c->rho.hi, &k_contr.hi);
        BigQ vc_num_hi = q_mul(&two, &subcool.hi);
        BigQ vc_den_lo = q_mul(&c->rho.lo, &k_contr.lo);
        IV v2_cav_sq = iv_make(q_div(&vc_num_lo, &vc_den_hi), q_div(&vc_num_hi, &vc_den_lo));
        SqrtIV v2_cav = iv_sqrt(v2_cav_sq, meta->bits);

        IV dv_cav = iv_make(q_sub(&v2_cav.lo, &v2.hi), q_sub(&v2_cav.hi, &v2.lo));

        IV mach2_sq = iv_make(q_div(&v2_sq.lo, &c->a_sound_sq.hi), q_div(&v2_sq.hi, &c->a_sound_sq.lo));
        SqrtIV mach2 = iv_sqrt(mach2_sq, meta->bits);

        BigQ v_ref_sq = q_sq(&c->v_ref);
        IV chi_sq = iv_make(q_div(&v1_sq.lo, &v_ref_sq), q_div(&v1_sq.hi, &v_ref_sq));
        SqrtIV chi = iv_sqrt(chi_sq, meta->bits);

        IV eta_sq = iv_div_pos(contr_drop, subcool);
        SqrtIV eta_cav = iv_sqrt(eta_sq, meta->bits);

        BigQ cd_den_hi = q_add(&one_m_rhi2, &c->zeta_c.hi);
        BigQ cd_den_lo = q_add(&one_m_rlo2, &c->zeta_c.lo);
        IV cd_sq = iv_make(q_div(&one_m_rhi2, &cd_den_hi), q_div(&one_m_rlo2, &cd_den_lo));
        SqrtIV cd = iv_sqrt(cd_sq, meta->bits);

        IV phi_sq = iv_make(q_div(&one, &k_contr.hi), q_div(&one, &k_contr.lo));
        SqrtIV phi_iso = iv_sqrt(phi_sq, meta->bits);

        InteriorWitness interior = check_interior_cav(c);

        if (case_is_point(c)) {
            require(q_eq(&m_cav.lo, &m_cav.hi), "point m_cav not exact");
            if (q_is_pos(&m_cav.lo)) {
                require(q_is_pos(&dv_cav.lo) && q_cmp(&eta_cav.hi, &one) < 0,
                        "point safe cavitation radical mismatch");
            } else if (q_is_neg(&m_cav.hi)) {
                require(q_is_neg(&dv_cav.hi) && q_cmp(&eta_cav.lo, &one) > 0,
                        "point cavitating radical mismatch");
            } else {
                require(q_eq(&eta_cav.lo, &one) && q_eq(&eta_cav.hi, &one) && eta_cav.exact_lo
                        && !q_is_pos(&dv_cav.lo) && !q_is_neg(&dv_cav.hi),
                        "point exact cavitation inception mismatch");
            }
            BigQ mach_lim_sq = q_sq(&c->mach_max);
            if (q_cmp(&mach2_sq.lo, &mach_lim_sq) <= 0) {
                require(q_cmp(&mach2.hi, &c->mach_max) <= 0, "point safe Mach radical mismatch");
            } else {
                require(q_cmp(&mach2.lo, &c->mach_max) > 0, "point violating Mach radical mismatch");
            }
            if (q_cmp(&chi_sq.lo, &one) >= 0) {
                require(q_cmp(&chi.lo, &one) >= 0, "point safe discharge radical mismatch");
            } else {
                require(q_cmp(&chi.hi, &one) < 0, "point choked discharge radical mismatch");
            }
        }

        unsigned flags = 0U;
        bool unresolved = false;

        if (!q_is_pos(&m_cav.hi) || !q_is_pos(&dv_cav.hi) || q_cmp(&eta_cav.lo, &one) >= 0) {
            flags |= FLAG_CAVITATION;
        } else if (!(q_is_pos(&m_cav.lo) && q_is_pos(&dv_cav.lo) && q_cmp(&eta_cav.hi, &one) < 0)) {
            unresolved = true;
        }

        if (q_cmp(&mach2.lo, &c->mach_max) > 0) {
            flags |= FLAG_MACH;
        } else if (q_cmp(&mach2.hi, &c->mach_max) > 0) {
            unresolved = true;
        }

        if (q_cmp(&chi.hi, &one) < 0) {
            flags |= FLAG_DISCHARGE;
        } else if (q_cmp(&chi.lo, &one) < 0) {
            unresolved = true;
        }

        if (q_cmp(&c->alpha.lo, &c->alpha_cap) > 0) {
            flags |= FLAG_EXTRACTION;
        } else if (q_cmp(&c->alpha.hi, &c->alpha_cap) > 0) {
            unresolved = true;
        }

        if (interior.has_witness) {
            flags |= FLAG_INTERIOR_CAV;
            ++n_icav;
        }

        const char *verdict;
        if (flags != 0U) {
            verdict = "VIOLATION";
            ++n_viol;
        } else if (unresolved) {
            verdict = "UNRESOLVED";
            ++n_unres;
        } else {
            verdict = "SAFE";
            ++n_safe;
        }

        out_str(out, "case ");
        out_str(out, c->case_id);
        out_char(out, ' ');
        out_str(out, c->kind_tag);
        out_char(out, '\n');
        out_iv_line(out, "k_tot", &k_tot);
        out_iv_line(out, "k_contr", &k_contr);
        out_iv_line(out, "q2", &q2);
        out_siv_line(out, "v2", &v2);
        out_siv_line(out, "v1", &v1);
        out_iv_line(out, "p2", &p2);
        out_iv_line(out, "m_cav", &m_cav);
        out_iv_line(out, "sigma_cav", &sigma_cav);
        out_siv_line(out, "v2_cav", &v2_cav);
        out_iv_line(out, "dv_cav", &dv_cav);
        out_siv_line(out, "mach2", &mach2);
        out_siv_line(out, "chi", &chi);
        out_siv_line(out, "eta_cav", &eta_cav);
        out_siv_line(out, "cd", &cd);
        out_siv_line(out, "phi_iso", &phi_iso);
        out_str(out, "interior ");
        out_char(out, interior.has_witness ? '1' : '0');
        out_char(out, ' ');
        out_q(out, &interior.beta_wit);
        out_char(out, ' ');
        out_q(out, &interior.m_cav_wit);
        out_char(out, '\n');
        out_str(out, "verdict ");
        out_str(out, verdict);
        out_char(out, ' ');
        out_uint(out, flags);
        out_char(out, '\n');
    }

    int slen = snprintf(
        summary_out, 256U,
        "summary roots=%u exact_roots=%u cases=%u safe=%u violation=%u unresolved=%u interior_cav=%u",
        meta->n_roots, exact_roots, meta->n_cases, n_safe, n_viol, n_unres, n_icav
    );
    require(slen > 0 && slen < 256, "summary format error");
    out_str(out, summary_out);
    out_char(out, '\n');
}

/* ==================== Independent Certificate Structural & Exact Verifier ==================== */

static void verify_cert_buffer(const SuiteMeta *meta, const uint8_t *cert, size_t cert_len,
                               const uint8_t *gen, size_t gen_len)
{
    Reader r = { cert, cert_len, 0U };
    char line[4096];
    char *toks[10];

    BigU one_u = bigu_from_u64(1U);
    BigU scale_den = bigu_shl_bits(&one_u, meta->bits);
    BigQ scale_step = q_reduce(false, one_u, scale_den);

    reader_next_line(&r, line, sizeof(line));
    require(strcmp(line, "VENTURI_SQRT_CERT 1") == 0, "invalid cert header");

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 10U) == 2U && strcmp(toks[0], "bits") == 0, "malformed cert bits");
    require(parse_uint_range(toks[1], MIN_BITS, MAX_BITS) == meta->bits, "cert bits mismatch");

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 10U) == 2U && strcmp(toks[0], "roots") == 0, "malformed cert roots");
    require(parse_uint_range(toks[1], 1U, MAX_ROOTS) == meta->n_roots, "cert roots count mismatch");

    for (unsigned i = 0; i < meta->n_roots; ++i) {
        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 6U && strcmp(toks[0], "root") == 0, "malformed cert root row");
        check_label(toks[1]);
        require(strcmp(toks[1], G_ROOTS[i].label) == 0, "root label mismatch");
        BigQ z = q_parse(toks[2]);
        BigQ lo = q_parse(toks[3]);
        BigQ hi = q_parse(toks[4]);
        unsigned ex = parse_uint_range(toks[5], 0U, 1U);
        require(q_eq(&z, &G_ROOTS[i].z), "root radicand mismatch");
        require(q_is_nonneg(&lo) && q_cmp(&lo, &hi) <= 0, "invalid root bracket ordering");
        BigQ lo2 = q_sq(&lo);
        BigQ hi2 = q_sq(&hi);
        if (ex == 1U) {
            require(q_eq(&lo, &hi) && q_eq(&lo2, &z), "false exact_square claim on root");
        } else {
            require(q_cmp(&lo2, &z) < 0 && q_cmp(&z, &hi2) < 0, "strict root endpoint square violation");
            BigQ width = q_sub(&hi, &lo);
            require(q_eq(&width, &scale_step), "non-adjacent dyadic bracket width");
        }
    }

    reader_next_line(&r, line, sizeof(line));
    require(split_tokens(line, toks, 10U) == 2U && strcmp(toks[0], "cases") == 0, "malformed cert cases");
    require(parse_uint_range(toks[1], 1U, MAX_CASES) == meta->n_cases, "cert cases count mismatch");

    static const char *const IV_TAGS_A[3] = { "k_tot", "k_contr", "q2" };
    static const char *const SIV_TAGS_A[2] = { "v2", "v1" };
    static const char *const IV_TAGS_B[3] = { "p2", "m_cav", "sigma_cav" };
    static const char *const SIV_TAGS_C[5] = { "mach2", "chi", "eta_cav", "cd", "phi_iso" };

    for (unsigned i = 0; i < meta->n_cases; ++i) {
        const CaseSpec *c = &G_CASES[i];
        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 3U && strcmp(toks[0], "case") == 0, "malformed cert case row");
        require(strcmp(toks[1], c->case_id) == 0 && strcmp(toks[2], c->kind_tag) == 0, "case header mismatch");

        for (unsigned k = 0; k < 3U; ++k) {
            reader_next_line(&r, line, sizeof(line));
            require(split_tokens(line, toks, 10U) == 3U && strcmp(toks[0], IV_TAGS_A[k]) == 0, "malformed iv row");
            (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));
        }
        for (unsigned k = 0; k < 2U; ++k) {
            reader_next_line(&r, line, sizeof(line));
            require(split_tokens(line, toks, 10U) == 5U && strcmp(toks[0], SIV_TAGS_A[k]) == 0, "malformed siv row");
            (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));
            (void)parse_uint_range(toks[3], 0U, 1U);
            (void)parse_uint_range(toks[4], 0U, 1U);
        }
        for (unsigned k = 0; k < 3U; ++k) {
            reader_next_line(&r, line, sizeof(line));
            require(split_tokens(line, toks, 10U) == 3U && strcmp(toks[0], IV_TAGS_B[k]) == 0, "malformed iv row");
            (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));
        }
        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 5U && strcmp(toks[0], "v2_cav") == 0, "malformed v2_cav row");
        (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));
        (void)parse_uint_range(toks[3], 0U, 1U);
        (void)parse_uint_range(toks[4], 0U, 1U);

        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 3U && strcmp(toks[0], "dv_cav") == 0, "malformed dv_cav row");
        (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));

        for (unsigned k = 0; k < 5U; ++k) {
            reader_next_line(&r, line, sizeof(line));
            require(split_tokens(line, toks, 10U) == 5U && strcmp(toks[0], SIV_TAGS_C[k]) == 0, "malformed siv row");
            (void)iv_make(q_parse(toks[1]), q_parse(toks[2]));
            (void)parse_uint_range(toks[3], 0U, 1U);
            (void)parse_uint_range(toks[4], 0U, 1U);
        }

        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 4U && strcmp(toks[0], "interior") == 0, "malformed interior row");
        unsigned hw = parse_uint_range(toks[1], 0U, 1U);
        BigQ bw = q_parse(toks[2]);
        BigQ mw = q_parse(toks[3]);
        if (hw == 1U) {
            require(q_cmp(&c->beta.lo, &bw) < 0 && q_cmp(&bw, &c->beta.hi) < 0, "interior witness outside beta box");
            require(!q_is_pos(&mw), "interior witness does not cavitate");
        } else {
            require(q_is_zero(&bw) && q_is_zero(&mw), "unexpected nonzero absent witness");
        }

        reader_next_line(&r, line, sizeof(line));
        require(split_tokens(line, toks, 10U) == 3U && strcmp(toks[0], "verdict") == 0, "malformed verdict row");
        bool valid_v = strcmp(toks[1], "SAFE") == 0 || strcmp(toks[1], "VIOLATION") == 0
                    || strcmp(toks[1], "UNRESOLVED") == 0;
        require(valid_v, "unknown verdict");
        (void)parse_uint_range(toks[2], 0U, ALL_FLAGS_MASK);
    }

    reader_next_line(&r, line, sizeof(line));
    require(strncmp(line, "summary ", 8U) == 0, "missing summary line");
    require(r.pos == r.len, "trailing bytes in certificate");

    require(cert_len == gen_len && memcmp(cert, gen, cert_len) == 0, "certificate byte mismatch");
}

int main(int argc, char **argv)
{
    if (argc == 3 && strcmp(argv[1], "--certify") == 0) {
        size_t in_len = read_all_file(argv[2], G_IN_BUF, MAX_BYTES);
        SuiteMeta meta = parse_suite_input(G_IN_BUF, in_len);
        OutBuf out = { G_GEN_BUF, MAX_BYTES, 0U };
        char summary[256];
        emit_certified_suite(&meta, &out, summary);
        require(fwrite(out.buf, 1U, out.len, stdout) == out.len, "stdout write failed");
        require(fflush(stdout) == 0, "stdout flush failed");
        return 0;
    }

    if (argc == 4 && strcmp(argv[1], "--verify") == 0) {
        size_t in_len = read_all_file(argv[2], G_IN_BUF, MAX_BYTES);
        size_t cert_len = read_all_file(argv[3], G_CERT_BUF, MAX_BYTES);
        SuiteMeta meta = parse_suite_input(G_IN_BUF, in_len);
        OutBuf out = { G_GEN_BUF, MAX_BYTES, 0U };
        char summary[256];
        emit_certified_suite(&meta, &out, summary);
        verify_cert_buffer(&meta, G_CERT_BUF, cert_len, out.buf, out.len);
        Sha256Ctx ctx;
        char hex[65];
        sha256_init(&ctx);
        sha256_update(&ctx, G_CERT_BUF, cert_len);
        sha256_final_hex(&ctx, hex);
        printf("verified %s sha256=%s\n", summary, hex);
        return 0;
    }

    fputs("Usage: venturi_sqrt_enclosure --certify INPUT | --verify INPUT CERT|-\n", stderr);
    return 2;
}
