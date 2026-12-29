/* Experimental multi-peer PCM routing, one native master. */
#define _GNU_SOURCE
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <netinet/in.h>
#include <dlfcn.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <fcntl.h>
#include "mv3_config.h"
#include "pcm_router_core.h"
#ifdef MV5_PERIOD_BYTES
#define FIXTURE_BYTES MV5_PERIOD_BYTES
#else
#define FIXTURE_BYTES MV3_BYTES
#endif

#ifndef LAB_MASTER_IP_LE
#error "compile for a specific master interface"
#endif
#ifndef MV2_LIBC
#define MV2_LIBC "libc.so.0"
#endif

#define LIMIT (256u * 1024u)
#ifndef MV2_MEDIA_PORT
#define MV2_MEDIA_PORT 26001
#endif
struct connection {
    struct mv3_state stream;
    unsigned char input[LIMIT], output[LIMIT];
    unsigned char *pair;
#if defined(MV4_LIVE) || defined(MV6_RING_BYTES)
    int pair_fd, ready_fd;
    size_t available;
#endif
#ifdef MV6_RING_BYTES
    int ack_fd;
#endif
    volatile int busy;
    int selected_fd;
    unsigned short selected_port;
};
static struct connection peers[MV3_COUNT];
static unsigned char *carrier;
static volatile int busy;
static void *libc;
static int resolved;
static ssize_t (*real_write)(int,const void*,size_t);
static ssize_t (*real_send)(int,const void*,size_t,int);
static ssize_t (*real_sendto)(int,const void*,size_t,int,const struct sockaddr*,socklen_t);
static ssize_t (*real_writev)(int,const struct iovec*,int);
static ssize_t (*real_sendmsg)(int,const struct msghdr*,int);
/* Debian MIPS glibc headers may redirect getsockopt to __getsockopt64.
 * The guest is uClibc, not glibc. Resolve the legacy socket ABI explicitly.
 * SO_TYPE has an int result, not a time-dependent socket option. */
static int (*real_getsockopt)(int,int,int,void*,socklen_t*);

static void die(const char *msg) {
    if (real_write) real_write(2,msg,strlen(msg));
    _exit(86);
}
static void acquire(void) { while (__sync_lock_test_and_set(&busy,1)) usleep(100); }
static void release(void) { __sync_lock_release(&busy); }

/* Called explicitly before wmrm_init. Also permits early libc users. */
static void resolve_locked(void) {
    if (__atomic_load_n(&resolved,__ATOMIC_ACQUIRE)) return;
    libc = dlopen(MV2_LIBC, RTLD_LAZY | RTLD_LOCAL);
    if (!libc) die("MV2_HEADER_FAIL libc\n");
    real_write = dlsym(libc,"write");
    real_send = dlsym(libc,"send");
    real_sendto = dlsym(libc,"sendto");
    real_writev = dlsym(libc,"writev");
    real_sendmsg = dlsym(libc,"sendmsg");
    real_getsockopt = dlsym(libc,"getsockopt");
    if (!real_write || real_write == write || !real_send || real_send == send ||
        !real_sendto || real_sendto == sendto || !real_writev || real_writev == writev ||
        !real_sendmsg || real_sendmsg == sendmsg || !real_getsockopt)
        die("MV2_HEADER_FAIL unresolved libc symbols\n");
    __atomic_store_n(&resolved,1,__ATOMIC_RELEASE);
}
static void resolve(void) {
    if (__atomic_load_n(&resolved,__ATOMIC_ACQUIRE)) return;
    acquire(); resolve_locked(); release();
}
static unsigned char *load(const char *path) {
    FILE *f=fopen(path,"rb");
    unsigned char *p=malloc(FIXTURE_BYTES);
    if (!f || !p || fread(p,1,FIXTURE_BYTES,f)!=FIXTURE_BYTES || fgetc(f)!=EOF)
        die("MV3_FAIL fixture\n");
    fclose(f);
    return p;
}
void mv2_header_init(void) {
    resolve();
    carrier=load("/pcm-bridge/carrier.pcm");
    for (unsigned i=0;i<MV3_COUNT;i++) {
        peers[i].selected_fd=-1;
#ifdef MV6_RING_BYTES
        char ack[64];
        snprintf(ack,sizeof(ack),"/pcm-acks/%u",i);
        peers[i].pair=malloc(MV6_RING_BYTES);
        peers[i].pair_fd=open(mv3_config[i].path,O_RDONLY);
        peers[i].ready_fd=open("/pcm-bridge/ready",O_RDONLY);
        peers[i].ack_fd=open(ack,O_WRONLY);
        if(!peers[i].pair || peers[i].pair_fd<0 || peers[i].ready_fd<0 || peers[i].ack_fd<0)
            die("MV3_FAIL ring input open\n");
#elif defined(MV4_LIVE)
        peers[i].pair=malloc(MV3_BYTES);
        peers[i].pair_fd=open(mv3_config[i].path,O_RDONLY);
        peers[i].ready_fd=open("/pcm-bridge/ready",O_RDONLY);
        if(!peers[i].pair || peers[i].pair_fd<0 || peers[i].ready_fd<0)
            die("MV3_FAIL live input open\n");
#else
        peers[i].pair=load(mv3_config[i].path);
#endif
    }
    real_write(1,"MV2_HEADER_INIT OK\n",19);
}
/* Release the shared audio timeline only after every requested join ACK. */
void mv3_wait_ready(void) {
    for (unsigned i=0;i<350;i++) {
        if (access("/pcm-bridge/start",F_OK)==0) return;
        usleep(100000);
    }
    die("MV3_FAIL join barrier timeout\n");
}
static void peer_lock(struct connection *c) {
    while (__sync_lock_test_and_set(&c->busy,1)) usleep(100);
}
static void peer_unlock(struct connection *c) { __sync_lock_release(&c->busy); }
void mv2_header_report(void) {
    for (unsigned i=0;i<MV3_COUNT;i++) {
        struct connection *c=&peers[i];
        peer_lock(c);
        char line[150];
        int n=snprintf(line,sizeof(line),
            "MV3_ROUTE_FINAL index=%u pcm=%u meta=%u pending=%u\n",
            i,c->stream.h.pcm,c->stream.h.meta,c->stream.h.pos);
        if(n>0 && n<(int)sizeof(line)) real_write(1,line,(size_t)n);
        peer_unlock(c);
    }
}
static struct connection *media(int fd) {
    struct sockaddr_in local, peer;
    socklen_t len=sizeof(local);
    memset(&local,0,sizeof(local));
    if(getsockname(fd,(struct sockaddr*)&local,&len)||len!=sizeof(local)||
       local.sin_family!=AF_INET||ntohs(local.sin_port)!=MV2_MEDIA_PORT) return NULL;
    int type=0; len=sizeof(type);
    if(real_getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&len)||len!=sizeof(type)||type!=SOCK_STREAM) return NULL;
    len=sizeof(peer);
    memset(&peer,0,sizeof(peer));
    if(getpeername(fd,(struct sockaddr*)&peer,&len)||len!=sizeof(peer)||
       peer.sin_family!=AF_INET||local.sin_addr.s_addr!=(unsigned)LAB_MASTER_IP_LE)
        die("MV3_FAIL invalid media socket\n");
    for(unsigned i=0;i<MV3_COUNT;i++) {
        if(peer.sin_addr.s_addr!=mv3_config[i].ip) continue;
        struct connection *c=&peers[i];
        peer_lock(c);
        if(!carrier || !c->pair) die("MV3_FAIL media before init\n");
        if(c->selected_fd<0) {c->selected_fd=fd;c->selected_port=peer.sin_port;}
        if(c->selected_fd!=fd||c->selected_port!=peer.sin_port)
            die("MV3_FAIL media reconnect\n");
        return c;
    }
    die("MV3_FAIL unexpected media peer\n");
    return NULL;
}
static void transform_failure(struct connection *c,const struct mv3_state *s,int reason) {
    char line[256];
    const char *why=reason==MV3_BAD_HEADER?"header":reason==MV3_BAD_POSITION?"position":
        reason==MV3_OUT_OF_RANGE?"bounds":reason==MV3_BAD_CARRIER?"carrier":"unknown";
    snprintf(line,sizeof(line),
        "MV3_FAIL reason=%s index=%u pcm=%u meta=%u pos=%u size=%u seq=%u sample=%u byte=%u expected=%u\n",
        why,(unsigned)(c-peers),s->h.pcm,s->h.meta,s->h.pos,s->h.size,s->seq,s->sample,
        s->bad_byte,s->expected_byte);
    die(line);
}
/* The host publishes the common fully-written byte prefix via the size of
 * a sparse readiness file. One reader per peer, under its socket lock.
 * No growing-file mmap and no cross-ABI synchronization objects. */
static size_t available(struct connection *c) {
#if defined(MV4_LIVE) || defined(MV6_RING_BYTES)
    off_t ready=lseek(c->ready_fd,0,SEEK_END);
    if(ready<0 || (size_t)ready<c->available || (size_t)ready>MV3_BYTES || ready%4096)
        die("MV3_FAIL invalid live watermark\n");
#ifdef MV6_RING_BYTES
    /* Producer cannot lap complete-record ACK, even during preview/send/commit. */
    size_t committed=(size_t)c->stream.h.pcm*4096u;
    if((size_t)ready<committed || (size_t)ready-committed>MV6_RING_BYTES)
        die("MV3_FAIL ring overwrite\n");
    while(c->available<(size_t)ready) {
        size_t slot=c->available % MV6_RING_BYTES;
        size_t count=(size_t)ready-c->available;
        if(count>MV6_RING_BYTES-slot)count=MV6_RING_BYTES-slot;
        if(lseek(c->pair_fd,(off_t)slot,SEEK_SET)!=(off_t)slot)
            die("MV3_FAIL ring seek\n");
        ssize_t got=read(c->pair_fd,c->pair+slot,count);
        if(got<=0)die("MV3_FAIL ring read\n");
        c->available+=(size_t)got;
    }
#else
    while(c->available<(size_t)ready) {
        ssize_t got=read(c->pair_fd,c->pair+c->available,(size_t)ready-c->available);
        if(got<=0) die("MV3_FAIL live input read\n");
        c->available+=(size_t)got;
    }
#endif
    return c->available;
#else
    (void)c;
    return MV3_BYTES;
#endif
}
static void preview(struct connection *c,const void *p,size_t n) {
    if(n>LIMIT) die("MV3_FAIL oversized write\n");
    struct mv3_state candidate=c->stream;
    size_t ready=available(c);
    int rc=mv3_transform(&candidate,p,c->output,n,carrier,c->pair,ready,
                     mv3_config[c-peers].marker);
#ifdef MV6_RING_BYTES
    /* A short producer scheduling miss may recover. Never fabricate silence. */
    for(unsigned retry=0;rc==MV3_OUT_OF_RANGE && ready<MV3_BYTES && retry<50;retry++) {
        usleep(2000);
        ready=available(c);candidate=c->stream;
        rc=mv3_transform(&candidate,p,c->output,n,carrier,c->pair,ready,
                         mv3_config[c-peers].marker);
    }
    if(rc==MV3_OUT_OF_RANGE && ready<MV3_BYTES)die("MV3_FAIL ring input underrun\n");
#elif defined(MV4_LIVE)
    if(rc==MV3_OUT_OF_RANGE && ready<MV3_BYTES)
        die("MV3_FAIL live input underrun\n");
#endif
    if(rc) transform_failure(c,&candidate,rc);
}
static void commit(struct connection *c,const void *p,ssize_t n) {
    if(n>0) {
        size_t ready=MV3_BYTES;
#if defined(MV4_LIVE) || defined(MV6_RING_BYTES)
        ready=c->available;
#endif
#ifdef MV6_RING_BYTES
        unsigned before=c->stream.h.pcm;
#endif
        int rc=mv3_transform(&c->stream,p,NULL,(size_t)n,carrier,c->pair,ready,
                           mv3_config[c-peers].marker);
        if(rc) transform_failure(c,&c->stream,rc);
#ifdef MV6_RING_BYTES
        if(c->stream.h.pcm!=before &&
           ftruncate(c->ack_fd,(off_t)c->stream.h.pcm*4096u)!=0)
            die("MV3_FAIL ring ACK\n");
#endif
    }
}
static size_t flatten(struct connection *c,const struct iovec *iov,size_t count) {
    if(count>1024) die("MV3_FAIL oversized vector\n");
    size_t n=0;
    for(size_t i=0;i<count;i++) {
        if(iov[i].iov_len>LIMIT-n) die("MV3_FAIL oversized vector\n");
        if(iov[i].iov_len) memcpy(c->input+n,iov[i].iov_base,iov[i].iov_len);
        n+=iov[i].iov_len;
    }
    return n;
}
static void flags_ok(int flags) {
    if (flags & MSG_OOB) die("MV2_HEADER_FAIL out of band media write\n");
}

ssize_t write(int fd,const void *p,size_t n) {
    resolve();
    struct connection *c=media(fd);
    if (!c) { return real_write(fd,p,n); }
    preview(c,p,n); ssize_t r = real_write(fd,c->output,n);
    commit(c,p,r); peer_unlock(c); return r;
}
ssize_t send(int fd,const void *p,size_t n,int flags) {
    resolve();
    struct connection *c=media(fd);
    if (!c) { return real_send(fd,p,n,flags); }
    flags_ok(flags); preview(c,p,n); ssize_t r = real_send(fd,c->output,n,flags);
    commit(c,p,r); peer_unlock(c); return r;
}
ssize_t sendto(int fd,const void *p,size_t n,int flags,const struct sockaddr *addr,socklen_t len) {
    resolve();
    struct connection *c=media(fd);
    if (!c) { return real_sendto(fd,p,n,flags,addr,len); }
    if (addr || len) die("MV2_HEADER_FAIL addressed media sendto\n");
    flags_ok(flags); preview(c,p,n); ssize_t r = real_sendto(fd,c->output,n,flags,addr,len);
    commit(c,p,r); peer_unlock(c); return r;
}
ssize_t writev(int fd,const struct iovec *iov,int count) {
    resolve();
    struct connection *c=media(fd);
    if (!c) { return real_writev(fd,iov,count); }
    if (count < 0) die("MV2_HEADER_FAIL invalid vector\n");
    size_t n = flatten(c,iov,(size_t)count);
    preview(c,c->input,n);
    struct iovec one = {c->output,n};
    ssize_t r = real_writev(fd,&one,1);
    commit(c,c->input,r); peer_unlock(c); return r;
}
ssize_t sendmsg(int fd,const struct msghdr *msg,int flags) {
    resolve();
    struct connection *c=media(fd);
    if (!c) { return real_sendmsg(fd,msg,flags); }
    if (msg->msg_name || msg->msg_namelen || msg->msg_controllen)
        die("MV2_HEADER_FAIL addressed/control media sendmsg\n");
    flags_ok(flags);
    size_t n = flatten(c,msg->msg_iov,msg->msg_iovlen);
    preview(c,c->input,n);
    struct iovec one = {c->output,n};
    struct msghdr copy = *msg;
    copy.msg_iov = &one; copy.msg_iovlen = 1;
    ssize_t r = real_sendmsg(fd,&copy,flags);
    commit(c,c->input,r); peer_unlock(c); return r;
}
