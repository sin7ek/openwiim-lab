/* Host loopback/stream test (synthetic data only; no physical player). */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <netinet/in.h>
#include "pcm_header_core.h"

void mv2_header_init(void);
void mv2_header_report(void);
int main(int argc,char **argv) {
    (void)argv;
    unsigned char pcm[4152],meta[56],got[4152],expected[4152];
    for (size_t i=0;i<sizeof(pcm);++i) pcm[i]=(unsigned char)(i*13);
    const unsigned char hdr[]={0x98,0xba,0xdc,0xfe,0x38,0x10,0,0,0x22,MV2_PCM_RATE&255,MV2_PCM_RATE>>8,0};
    memcpy(pcm,hdr,sizeof(hdr));
    memcpy(expected,pcm,sizeof(pcm));expected[9]=MV2_WIRE_RATE&255;expected[10]=MV2_WIRE_RATE>>8;
    memcpy(pcm+456,hdr,sizeof(hdr));  /* record-like bytes in audio must not change */
    memcpy(expected+456,hdr,sizeof(hdr));
    memset(meta,0,sizeof(meta));memcpy(meta,hdr,4);meta[4]=56;
    struct mv2_hdr s={0};
    for(size_t i=0;i<sizeof(pcm);i++)
        assert(!mv2_header_transform(&s,pcm+i,got+i,1));
    assert(s.pcm==1 && s.pos==0 && !memcmp(got,expected,sizeof(pcm)));
    assert(!mv2_header_transform(&s,meta,got,sizeof(meta)) && s.meta==1);
    assert(!memcmp(got,meta,sizeof(meta)));
    /* Preview a full write, then commit a partial write and retry the suffix. */
    struct mv2_hdr tmp=s;
    assert(!mv2_header_transform(&tmp,pcm,got,sizeof(pcm)));
    assert(!mv2_header_transform(&s,pcm,NULL,10));
    assert(!mv2_header_transform(&s,pcm+10,got+10,sizeof(pcm)-10));
    assert(s.pcm==2 && !memcmp(got,expected,sizeof(pcm)));
    pcm[10]=0;tmp=s;assert(mv2_header_transform(&tmp,pcm,got,sizeof(pcm))<0);pcm[10]=MV2_PCM_RATE>>8;
    mv2_header_init();
    int server=socket(AF_INET,SOCK_STREAM,0),client=socket(AF_INET,SOCK_STREAM,0);
    assert(server>=0&&client>=0);
    int reuse=1;setsockopt(server,SOL_SOCKET,SO_REUSEADDR,&reuse,sizeof(reuse));
    struct sockaddr_in addr={0};
    addr.sin_family=AF_INET;addr.sin_port=htons(MV2_MEDIA_PORT);addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    assert(bind(server,(struct sockaddr*)&addr,sizeof(addr))==0);
    assert(listen(server,1)==0);
    assert(connect(client,(struct sockaddr*)&addr,sizeof(addr))==0);
    int fd=accept(server,NULL,NULL);assert(fd>=0);
    if(argc>1){pcm[10]=0;write(fd,pcm,sizeof(pcm));return 99;}
    assert(send(fd,pcm,9,0)==9);
    assert(write(fd,pcm+9,1)==1);
    struct iovec vec[2]={{pcm+10,15},{pcm+25,sizeof(pcm)-25}};
    assert(writev(fd,vec,2)==(ssize_t)(sizeof(pcm)-10));
    assert(sendto(fd,meta,sizeof(meta),0,NULL,0)==(ssize_t)sizeof(meta));
    struct msghdr msg={0};vec[0].iov_base=pcm;vec[0].iov_len=7;vec[1].iov_base=pcm+7;vec[1].iov_len=sizeof(pcm)-7;
    msg.msg_iov=vec;msg.msg_iovlen=2;
    assert(sendmsg(fd,&msg,0)==(ssize_t)sizeof(pcm));
    /* Verify every byte, not just the marker. */
    assert(recv(client,got,sizeof(got),MSG_WAITALL)==sizeof(got)&&!memcmp(got,expected,sizeof(got)));
    assert(recv(client,got,sizeof(meta),MSG_WAITALL)==sizeof(meta)&&!memcmp(got,meta,sizeof(meta)));
    assert(recv(client,got,sizeof(got),MSG_WAITALL)==sizeof(got)&&!memcmp(got,expected,sizeof(got)));
    close(fd);close(client);close(server);
    /* regular pipe writes must be unchanged */
    int pp[2];assert(pipe(pp)==0);
    assert(write(pp[1],pcm,sizeof(pcm))==sizeof(pcm));
    assert(read(pp[0],got,sizeof(pcm))==sizeof(pcm)&&!memcmp(got,pcm,sizeof(pcm)));
    close(pp[0]);close(pp[1]);
    mv2_header_report();
    return 0;
}
