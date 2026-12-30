# OpenSurround eARC hardware investigation — 2026-12-30

Goal: an audio-only eARC sink for the owner's TCL television which delivers
decoded PCM to the existing NUC or hosts the distribution master itself.
Use ordinary supported audio paths; no HDCP bypass or protected-media capture
workaround. The part must be a genuine eARC receiver, not an ordinary HDMI
capture input or an eARC transmitter. The current Khadas path is an integration
reference, not proof of our own end-to-end delay.

## Three implementation paths

1. **Baseline: VIM3L + Ethernet.** Khadas publishes VIM3/3L schematics and
   the S905D3 manual; its eARC pins are integrated in the SoC. The existing
   vim3l-earc project is a practical six-channel reference. More CPU/RAM on
   a different board does not guarantee eARC hardware and driver support.
2. **Modular prototype: dedicated eARC receiver + Pi 5/CM5 or i.MX8M Plus.**
   The receiver handles the physical ARC/eARC link and exports digital audio
   on I2S (or TDM where supported). A faster SBC performs decoding, buffering,
   and network transport. CM5/RP1 I2S1 can consume an external clock and has
   four SD input lanes (eight stereo-multiplexed audio channels total).
   Raspberry Pi's official whitepaper explicitly says TDM is not supported
   by the Pi SBCs; choose four-lane I2S rather than single-wire TDM. Kernel
   ASoC configuration and actual continuous capture are still required.
   The i.MX8M Plus has multiple SAI lanes and native TDM support, subject
   to SOM pin routing and driver support.
3. **Compact USB bridge: dedicated eARC receiver + XMOS XU316.**
   No Linux SBC in the bridge; UAC2 capture to the existing NUC. The
   XMOS multichannel reference board/configuration handles up to eight
   channels at 192 kHz; adapting it to external eARC audio and clock
   recovery requires firmware/hardware engineering. The NUC performs all
   decoding and routing. A custom device would need reliable format/status
   signaling; compressed audio must not be presented as LPCM.

## Candidate receivers

| Part / module | Public evidence | Limitation |
| --- | --- | --- |
| Circal eARC/ARC module | 8ch 24-bit/192kHz via four I2S lanes; SPI control; 5V supply | pricing, availability, full control/API and actual clocking not verified |
| ITE IT6620B | dedicated receiver, I2S/TDM/DSD/SPDIF, up to 16ch LPCM layout, CEC PHY | request datasheet, evaluation board, samples, SDK/firmware and supply; transmitter IT6621 is unsuitable |
| Explore EP92H1 | up to 8ch unencrypted LPCM and IEC61937 out | verify specific revision/package, clocking, firmware and sourcing |
| Lattice SiI9437 | four-lane I2S, 8ch receiver, documented | CP9437 evaluation kit marked obsolete, verify silicon lifecycle |

Passing compressed Dolby or DTS formats is not the same as decoding or
rendering them. Do not advertise a format in the eARC capability data
structure unless the entire downstream pipeline can safely handle it.
5.1.2 requires actual height content and renderer support; 7.1 is not 5.1.2.

## Proposed OpenSurround Bridge hardware revision 0

Start with a modular eARC evaluation module and Pi 5 (reuse OS/driver
work on a later CM5 carrier). Use external eARC-recovered BCLK/LRCLK where
supported. Confirm I/O voltage, word size, four-lane bit timing, clock
ownership, MCLK requirement, level translation, cable/link/ESD design,
CEC and wake behavior, DDC/HPD and capability data. Never connect HDMI
return-channel signals directly to GPIO. Use the actual reference design
and the manufacturer's documented interface. Provide a firmware update
path, diagnostic console, status/lock/format reporting, hard mute on unknown
format or loss of lock, independent power, Gigabit Ethernet, optional USB
and later PoE. A modular prototype avoids BGA DDR/PMIC board design.
A production carrier would require electrical design review, compliance
and license review, PCB layout, bring-up and supply validation. No schematic,
BOM or fabricated PCB is yet validated.

Initial target: 8ch PCM 48 kHz, S16LE for existing Master V7 compatibility.
Next: preserve 24-bit native capture and sample metadata (Master still limited
today), 96/192 kHz capture where supported, layout-aware routing and measured
ASRC. 8ch 192 kHz/24-bit packed PCM = 36.864 Mbit/s, manageable over wired
Gigabit Ethernet; bandwidth is not the primary latency bottleneck.
Run local GPIO/ALSA capture tests, compare captured sample counters/channel
IDs with a known source; test 2/6/8 channel negotiation, format changes,
power cycling, HDMI CEC interactions, eARC fallback, queue/clock metrics,
and use the owner's UMIK-1 for actual audio latency and alignment.

## Sources

- [Khadas VIM3/3L hardware documentation](https://docs.khadas.com/products/sbc/vim3/hardware/docs)
- [vim3l-earc reference bridge](https://github.com/rafaelmosquim/vim3l-earc)
- [Circal module](https://www.circalengineering.com/earc-arc-audio-receiver-module.html)
- [ITE receiver and transmitter comparison (Macnica)](https://www.macnica.com/apac/anstek/en/products-support/products/ite/it6620b-_-it6621-hdmi-arc-earc-/)
- [Explore EP92H1](https://www.epmi.com.tw/hdmi-arc-earc/ep92h1/)
- [Lattice eARC](https://www.latticesemi.com/Products/ASSPs/HDMI21eARC)
- [CP9437 evaluation board lifecycle](https://www.digikey.com/en/products/detail/lattice-semiconductor-corporation/CP9437/7672116)
- [Raspberry Pi I2S whitepaper](https://pip-assets.raspberrypi.com/categories/1259-audio-camera-and-display/documents/RP-009699-WP-1-Using%20the%20I2S%20peripherals%20on%20Raspberry%20Pi%20SBCs.pdf)
- [NXP i.MX8M Plus reference manual](https://www.nxp.com/docs/en/reference-manual/IMX8MPRM.pdf)
- [XMOS multichannel reference software](https://github.com/xmos/sw_usb_audio/blob/develop/doc/rst/app_316_mc.rst)
