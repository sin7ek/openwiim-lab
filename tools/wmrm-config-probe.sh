#!/usr/bin/env bash
# Isolated ABI probe for the exact privately obtained Arylic 4.2 library.
# No initialization, device identity, network, audio, or persistent writes.
set -euo pipefail
root="$(realpath "${1:-evidence/firmware/arylic-rootfs}")"
lib="$root/system/workdir/lib/libwmrm.so"
expected=88cc9120f3c719b98d880694ca1c49679aea5157e3020007bd64d4e7035bb0e2
actual="$(sha256sum "$lib" | cut -d ' ' -f1)"
if [[ "$actual" != "$expected" ]]; then
    echo "STOP: library differs from the statically reviewed ELF." >&2
    exit 2
fi
qemu="$(realpath "$(command -v qemu-mipsel)")"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
cat > "$tmp/probe.S" <<'ASM'
    .abicalls
    .set noreorder
    .text
    .globl _start
    .ent _start
_start:
    bal 1f
    nop
1:
    .cpload $ra
    addiu $sp,$sp,-32
    sw $gp,16($sp)

    la $a0,codec_key
    la $a1,mp3
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bnez $v0,fail_mp3
    nop
    lw $t0,%got(g_wmrm_instance)($gp)
    lw $t1,156($t0)
    li $t2,1
    bne $t1,$t2,fail_mp3
    nop

    la $a0,codec_key
    la $a1,pcm
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bnez $v0,fail_pcm
    nop
    lw $t0,%got(g_wmrm_instance)($gp)
    lw $t1,156($t0)
    bnez $t1,fail_pcm
    nop

    la $a0,bitrate_key
    la $a1,bitrate
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    bnez $v0,fail_bitrate
    nop
    lw $t0,%got(g_wmrm_instance)($gp)
    lw $t1,128($t0)
    li $t2,320
    bne $t1,$t2,fail_bitrate
    nop

    la $a0,bitrate_key
    la $a1,invalid_bitrate
    lw $25,%call16(wmrm_config)($gp)
    jalr $25
    nop
    lw $gp,16($sp)
    li $t2,-1
    bne $v0,$t2,fail_invalid
    nop
    lw $t0,%got(g_wmrm_instance)($gp)
    lw $t1,128($t0)
    li $t2,320
    bne $t1,$t2,fail_invalid
    nop
    li $a0,0
    b finish
    nop
fail_mp3:
    li $a0,10
    b finish
    nop
fail_pcm:
    li $a0,11
    b finish
    nop
fail_bitrate:
    li $a0,12
    b finish
    nop
fail_invalid:
    li $a0,13
finish:
    li $v0,4001
    syscall
    break
    .end _start
    .section .rodata
codec_key: .asciz "compress_algrithom"
mp3: .asciz "mp3"
pcm: .asciz "pcm"
bitrate_key: .asciz "max_bitrate"
bitrate: .asciz "320"
invalid_bitrate: .asciz "1"
ASM
mipsel-linux-gnu-gcc -mips32r2 -mabi=32 -mhard-float -fPIC -nostdlib -no-pie \
  -Wl,-e,_start -Wl,--hash-style=sysv \
  -Wl,--dynamic-linker=/lib/ld-uClibc.so.0 \
  -Wl,--allow-shlib-undefined \
  -Wl,-rpath-link,"$root/system/workdir/lib" -Wl,-rpath-link,"$root/lib" \
  -Wl,--no-as-needed -L"$root/system/workdir/lib" -L"$root/lib" \
  "$tmp/probe.S" -l:libwmrm.so -l:libcrypto.so.1.1 -l:libpthread.so.0 \
  -l:librt.so.0 -l:libdl.so.0 -l:libc.so.0 -o "$tmp/probe"
echo "Running isolated config probe (no network, no WMRM init)..."
rc=0
timeout 15s bwrap --unshare-all --die-with-parent --new-session \
  --ro-bind "$root" /guest --ro-bind "$qemu" /qemu-mipsel \
  --ro-bind "$tmp/probe" /probe --proc /proc --dev /dev --tmpfs /tmp \
  -- /qemu-mipsel -L /guest \
  -E LD_LIBRARY_PATH=/guest/system/workdir/lib:/guest/lib /probe || rc=$?
case "$rc" in
  0) echo "PASS: MP3=1, PCM=0, max_bitrate=320, invalid=1 rejected and value unchanged.";;
  10) echo "FAIL: MP3 config or field verification";;
  11) echo "FAIL: PCM config or field verification";;
  12) echo "FAIL: bitrate config or field verification";;
  13) echo "FAIL: invalid bitrate rejection or field verification";;
  *) echo "Probe execution error: $rc";;
esac
exit "$rc"
