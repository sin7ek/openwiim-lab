#ifndef MV2_PCM_HEADER_CORE_H
#define MV2_PCM_HEADER_CORE_H
/*
 * Bounded stream transformer for one observed A31 stereo PCM framing.
 * All validation is on original bytes. Caller commits state only for bytes
 * accepted by the socket, so retries/short writes never advance the parser.
 * This is a hypothesis test, not a Linkplay format specification.
 */
#include <stddef.h>

#ifndef MV2_PCM_RATE
#define MV2_PCM_RATE 44100
#endif
#if MV2_PCM_RATE != 44100 && MV2_PCM_RATE != 48000
#error "Unsupported PCM header input rate"
#endif
#define MV2_WIRE_RATE (MV2_PCM_RATE / 10)

struct mv2_hdr {
    unsigned pos, size, pcm, meta;
};

static int mv2_header_transform(struct mv2_hdr *s, const unsigned char *in,
                                unsigned char *out, size_t n)
{
    static const unsigned char magic[] = {0x98, 0xba, 0xdc, 0xfe};
    for (size_t i = 0; i < n; ++i) {
        unsigned p = s->pos, b = in[i], v = b;
        if (p < 4) {
            if (b != magic[p]) return -1;
        } else if (p == 4) {
            s->size = b;
        } else if (p == 5) {
            s->size |= b << 8;
            /* Exactly the observed 56-byte metadata and 1024-frame PCM records. */
            if (s->size != 56 && s->size != 4152) return -1;
        } else if (p == 6 || p == 7) {
            if (b != 0) return -1;
        } else if (p >= 8 && p <= 11) {
            static const unsigned char original[] = {0x22, MV2_PCM_RATE & 255, MV2_PCM_RATE >> 8, 0x00};
            static const unsigned char proposed[] = {0x22, MV2_WIRE_RATE & 255, MV2_WIRE_RATE >> 8, 0x00};
            unsigned index = p - 8;
            if (s->size == 56) {
                if (b != 0) return -1;
            } else {
                if (b != original[index]) return -1;
                v = proposed[index];  /* ONLY offsets 9 and 10 differ */
            }
        }
        if (out) out[i] = (unsigned char)v;
        if (++s->pos == s->size && s->pos >= 56) {
            if (s->size == 56) ++s->meta; else ++s->pcm;
            s->pos = s->size = 0;
        }
    }
    return 0;
}
#endif
