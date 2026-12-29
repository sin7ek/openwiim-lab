/*
 * Opt-in socket interposition in our temporary synthetic master executable.
 * Only one IPv4 TCP media connection to the nominated receiver is eligible.
 * No relay, network routing, root permissions or firmware modification.
 * Native calls on all other sockets/fds are forwarded untouched.
 */
#define _GNU_SOURCE
#include <sys/types.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <netinet/in.h>
#include <dlfcn.h>
#include <unistd.h>
#include <stdio.h>
#include <string.h>
#include "pcm_header_core.h"

#ifndef LAB_RECEIVER_IP_LE
#error "compile for a specific receiver"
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
static struct mv2_hdr stream;
static unsigned char input[LIMIT], output[LIMIT];
static volatile int busy;
static int selected_fd = -1;
static unsigned short selected_port;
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
void mv2_header_init(void) {
    acquire(); resolve_locked();
    static const char ok[] = "MV2_HEADER_INIT OK\n";
    real_write(1,ok,sizeof(ok)-1);
    release();
}

void mv2_header_report(void) {
    acquire(); resolve_locked();
    char line[128];
    int n = snprintf(line,sizeof(line),"MV2_HEADER_FINAL pcm=%u meta=%u pending=%u\n",
                     stream.pcm,stream.meta,stream.pos);
    if (n > 0 && n < (int)sizeof(line)) real_write(1,line,(size_t)n);
    release();
}

/* Exact local IP, port and TCP peer. Other descriptors never wait on media I/O. */
static int media(int fd) {
    struct sockaddr_in local, peer;
    socklen_t len = sizeof(local);
    memset(&local,0,sizeof(local));
    if (getsockname(fd,(struct sockaddr*)&local,&len) || len != sizeof(local) ||
        local.sin_family != AF_INET || ntohs(local.sin_port) != MV2_MEDIA_PORT) return 0;
    int type = 0; len = sizeof(type);
    if (real_getsockopt(fd,SOL_SOCKET,SO_TYPE,&type,&len) ||
        len != sizeof(type) || type != SOCK_STREAM) return 0;
    len = sizeof(peer);
    memset(&peer,0,sizeof(peer));
    if (getpeername(fd,(struct sockaddr*)&peer,&len) || len != sizeof(peer) ||
        peer.sin_family != AF_INET || local.sin_addr.s_addr != (unsigned)LAB_MASTER_IP_LE ||
        peer.sin_addr.s_addr != (unsigned)LAB_RECEIVER_IP_LE)
        die("MV2_HEADER_FAIL unexpected media peer\n");
    acquire();
    if (selected_fd < 0) { selected_fd = fd; selected_port = peer.sin_port; }
    if (fd != selected_fd || peer.sin_port != selected_port)
        die("MV2_HEADER_FAIL multiple media connections\n");
    return 1;
}

static void preview(const void *p,size_t n) {
    if (n > LIMIT) die("MV2_HEADER_FAIL oversized write\n");
    struct mv2_hdr candidate = stream;
    if (mv2_header_transform(&candidate,p,output,n))
        die("MV2_HEADER_FAIL unexpected record bytes\n");
}
static void commit(const void *p,ssize_t n) {
    if (n > 0 && mv2_header_transform(&stream,p,NULL,(size_t)n))
        die("MV2_HEADER_FAIL parser state\n");
}
static size_t flatten(const struct iovec *iov,size_t count) {
    if (count > 1024) die("MV2_HEADER_FAIL oversized vector\n");
    size_t n = 0;
    for (size_t i = 0; i < count; ++i) {
        if (iov[i].iov_len > LIMIT - n) die("MV2_HEADER_FAIL oversized vector\n");
        if (iov[i].iov_len) memcpy(input+n,iov[i].iov_base,iov[i].iov_len);
        n += iov[i].iov_len;
    }
    return n;
}
static void flags_ok(int flags) {
    if (flags & MSG_OOB) die("MV2_HEADER_FAIL out of band media write\n");
}

ssize_t write(int fd,const void *p,size_t n) {
    resolve();
    if (!media(fd)) { return real_write(fd,p,n); }
    preview(p,n); ssize_t r = real_write(fd,output,n);
    commit(p,r); release(); return r;
}
ssize_t send(int fd,const void *p,size_t n,int flags) {
    resolve();
    if (!media(fd)) { return real_send(fd,p,n,flags); }
    flags_ok(flags); preview(p,n); ssize_t r = real_send(fd,output,n,flags);
    commit(p,r); release(); return r;
}
ssize_t sendto(int fd,const void *p,size_t n,int flags,const struct sockaddr *addr,socklen_t len) {
    resolve();
    if (!media(fd)) { return real_sendto(fd,p,n,flags,addr,len); }
    if (addr || len) die("MV2_HEADER_FAIL addressed media sendto\n");
    flags_ok(flags); preview(p,n); ssize_t r = real_sendto(fd,output,n,flags,addr,len);
    commit(p,r); release(); return r;
}
ssize_t writev(int fd,const struct iovec *iov,int count) {
    resolve();
    if (!media(fd)) { return real_writev(fd,iov,count); }
    if (count < 0) die("MV2_HEADER_FAIL invalid vector\n");
    size_t n = flatten(iov,(size_t)count);
    preview(input,n);
    struct iovec one = {output,n};
    ssize_t r = real_writev(fd,&one,1);
    commit(input,r); release(); return r;
}
ssize_t sendmsg(int fd,const struct msghdr *msg,int flags) {
    resolve();
    if (!media(fd)) { return real_sendmsg(fd,msg,flags); }
    if (msg->msg_name || msg->msg_namelen || msg->msg_controllen)
        die("MV2_HEADER_FAIL addressed/control media sendmsg\n");
    flags_ok(flags);
    size_t n = flatten(msg->msg_iov,msg->msg_iovlen);
    preview(input,n);
    struct iovec one = {output,n};
    struct msghdr copy = *msg;
    copy.msg_iov = &one; copy.msg_iovlen = 1;
    ssize_t r = real_sendmsg(fd,&copy,flags);
    commit(input,r); release(); return r;
}
