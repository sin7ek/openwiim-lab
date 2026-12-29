#ifndef MV3_ROUTER_CORE_H
#define MV3_ROUTER_CORE_H
#include <stddef.h>
#include "pcm_header_core.h"

/* A31 PCM only. Validate native framing, frame position and original carrier
 * before substituting a pair. State is advanced only for accepted TCP bytes. */
struct mv3_state { struct mv2_hdr h; unsigned seq, sample; };
static int mv3_transform(struct mv3_state *s, const unsigned char *in,
        unsigned char *out, size_t n, const unsigned char *carrier,
        const unsigned char *pair, size_t payload_size, unsigned marker) {
    for (size_t i=0;i<n;++i) {
        unsigned p=s->h.pos, b=in[i], v=b, transformed;
        if (p==0) s->seq=s->sample=0;
        if (p>=12 && p<16) s->seq |= b << (8*(p-12));
        if (p>=16 && p<20) s->sample |= b << (8*(p-16));
        if (s->h.size==4152 && p==19 &&
            (s->seq!=s->h.pcm || s->sample!=s->h.pcm*1024u ||
             (size_t)s->sample*4+4096>payload_size)) return -1;
        if (s->h.size==4152 && p>=56) {
            size_t off=(size_t)s->sample*4+p-56;
            if (off>=payload_size || b!=carrier[off]) return -1;
            v=pair[off];
        }
        unsigned char tmp;
        if (mv2_header_transform(&s->h,in+i,&tmp,1)) return -1;
        transformed=tmp;
        if (p<56) {
            v=transformed;
            if (marker==MV2_PCM_RATE && (p==9 || p==10)) v=b;
        }
        if (out) out[i]=(unsigned char)v;
    }
    return 0;
}
#endif
