#ifndef LAB_MASTER_IP
#error "Define LAB_MASTER_IP as a quoted IPv4 address"
#endif
#ifndef LAB_MASTER_IP_LE
#error "Define LAB_MASTER_IP_LE as the IPv4 address in little-endian integer form"
#endif

    .abicalls
    .set noreorder
    .text
    .globl _start

_start:
    bal 1f
    nop
1:
    .cpload $ra

    addiu $sp,$sp,-32
    sw $gp,16($sp)

    la $a0,callbacks
    lw $25,%call16(wmrm_init)($gp)
    jalr $25
    nop

    lw $gp,16($sp)

    beqz $v0,failed
    nop

    move $s0,$v0

    li $a0,1
    la $a1,success
    li $a2,13
    li $v0,4004
    syscall


    move $a0,$s0
    lw $25,%call16(wmrm_update)($gp)
    jalr $25
    nop
    lw $gp,16($sp)


    li $a0,1
    lw $25,%call16(sleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)



    li $s2,30

wait_slave:
    move $a0,$s0
    lw $25,%call16(wmrm_has_slaves)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    bgtz $v0,slave_ready
    nop

    li $a0,1
    lw $25,%call16(sleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    addiu $s2,$s2,-1
    bnez $s2,wait_slave
    nop
    b failed
    nop

slave_ready:
    la $a0,codec_key

    la $a1,codec_value
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bltz $v0,failed
    nop
    la $a0,pcm_params

    lw $25,%call16(wmrm_sound_init)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    beqz $v0,failed
    nop
    move $s1,$v0

    li $a0,1
    la $a1,sound_ok
    li $a2,14
    li $v0,4004
    syscall


    li $a0,1
    lw $25,%call16(sleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)


    la $s2,pcm_data
    la $s3,pcm_end
    subu $s3,$s3,$s2
    li $s5,100

write_loop:
    beqz $s3,playback_done
    nop

    li $s4,4096
    sltu $t0,$s3,$s4
    movn $s4,$s3,$t0

    move $a0,$s1
    move $a1,$s2
    move $a2,$s4
    lw $25,%call16(wmrm_sound_write)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    bltz $v0,failed
    nop
    sltu $t0,$s4,$v0
    bnez $t0,failed
    nop

    beqz $v0,write_retry
    nop

    andi $t0,$v0,3
    bnez $t0,failed
    nop

    addu $s2,$s2,$v0
    subu $s3,$s3,$v0
    li $s5,100

    li $t0,1000000
    multu $v0,$t0
    mflo $t1
    li $t0,176400
    divu $t1,$t0
    mflo $a0

    lw $25,%call16(usleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    b write_loop
    nop

write_retry:
    addiu $s5,$s5,-1
    beqz $s5,failed
    nop
    li $a0,10000
    lw $25,%call16(usleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    b write_loop
    nop

playback_done:
    li $a0,1
    la $a1,write_ok
    li $a2,13
    li $v0,4004
    syscall

    li $a0,2
    lw $25,%call16(sleep)($gp)
    jalr $25
    nop
    lw $gp,16($sp)


    move $a0,$s1
    lw $25,%call16(wmrm_sound_deinit)($gp)
    jalr $25
    nop
    lw $gp,16($sp)

    move $a0,$s0
    lw $25,%call16(wmrm_deinit)($gp)
    jalr $25
    nop

    li $a0,0
    b finish
    nop

failed:
    li $a0,1

finish:
    li $v0,4246
    syscall
    break

    .macro CALLBACK name,code
\name:
    li $a0,\code
    li $v0,4246
    syscall
    break
    .endm

    
cb0:
    lw $t0,20($sp)
    beqz $t0,null_audio_init
    nop
    li $t1,2048
    sw $t1,0($t0)

null_audio_init:
    li $a0,1
    lui $a1,%hi(null_ok)
    addiu $a1,$a1,%lo(null_ok)
    li $a2,19
    li $v0,4004
    syscall

    move $v0,$zero
    jr $ra
    nop

    
cb1:
    move $v0,$zero
    jr $ra
    nop

    
cb2:
    move $v0,$a2
    jr $ra
    nop

    
cb3:
    sw $zero,0($a1)
    li $t0,2048
    sw $t0,0($a2)
    li $v0,1
    jr $ra
    nop

    CALLBACK cb4,44
    CALLBACK cb5,45
    
cb6:
    lui $t0,%hi(node)
    addiu $t0,$t0,%lo(node)
    li $t1,187

copy_identity:
    lw $t2,0($t0)
    sw $t2,0($a1)
    addiu $t0,$t0,4
    addiu $a1,$a1,4
    addiu $t1,$t1,-1
    bnez $t1,copy_identity
    nop

    li $a0,1
    lui $a1,%hi(identity_ok)
    addiu $a1,$a1,%lo(identity_ok)
    li $a2,21
    li $v0,4004
    syscall

    move $v0,$zero
    jr $ra
    nop

    
cb7:
    lui $t0,%hi(local_ip)
    addiu $t0,$t0,%lo(local_ip)

copy_ip:
    lbu $t1,0($t0)
    sb $t1,0($a1)
    addiu $t0,$t0,1
    addiu $a1,$a1,1
    bnez $t1,copy_ip
    nop

    li $a0,1
    lui $a1,%hi(ip_ok)
    addiu $a1,$a1,%lo(ip_ok)
    li $a2,16
    li $v0,4004
    syscall

    li $v0,LAB_MASTER_IP_LE
    jr $ra
    nop


cb8:
    li $t0,2
    bne $a1,$t0,check_notify
    nop

    li $a0,1
    lui $a1,%hi(slave_added)
    addiu $a1,$a1,%lo(slave_added)
    li $a2,21
    li $v0,4004
    syscall

    move $v0,$zero
    jr $ra
    nop

check_notify:

    bnez $a1,unexpected_notify
    nop
    bnez $a2,unexpected_notify
    nop

    move $v0,$zero
    jr $ra
    nop

unexpected_notify:
    li $a0,48
    li $v0,4246
    syscall
    break

    .data
    .align 2
callbacks:
    .word v_init,v_close,v_write,v_status,cb4,cb5
    .word cb6,cb7,cb8,0,0
success:
    .ascii "WMRM INIT OK\n"

    .data
    .align 2
node:
    .space 4
    .asciz "OpenSurround-Lab"
    .org node+36
    .asciz "A05300000000000000000001"
    .org node+100
    .asciz "4.2"
    .org node+132
    .asciz "OpenSurround"
    .org node+164
    .word 0
    .org node+168
    .asciz "0.1.0"
    .org node+204
    .word 5
    .org node+748

identity_ok:
    .ascii "IDENTITY CALLBACK OK\n"

    .data
local_ip:
    .asciz LAB_MASTER_IP
ip_ok:
    .ascii "CB7 LOCAL IP OK\n"

    .data
slave_added:
    .ascii "CB8 SLAVE ADDED OK!\n"

    .data
    .align 2
pcm_params:
    .word 1,2,44100,2,0,0
sound_ok:
    .ascii "SOUND INIT OK\n"

    .data
null_ok:
    .ascii "NULL AUDIO INIT OK\n"

    .data
codec_key:
    .asciz "compress_algrithom"
codec_value:
    .asciz "pcm"
write_ok:
    .ascii "PCM WRITE OK"
    .byte 10
    .align 2
pcm_data:
    .incbin "test.pcm"
pcm_end:
