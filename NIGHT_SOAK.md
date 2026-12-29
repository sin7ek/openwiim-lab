# Night soak — V7.3 / Lab 0.13.4 (experimental)

Run the opt-in CLI **on the NUC**, in the same local account as the Lab. The [verified V7.2 reference results](docs/PCM_RESEARCH_RESULTS.md) are the starting point; the overnight result is not yet available.
Both the Lab main branch and experiment/master-v2 must be updated. The
existing 7.2 reference commits remain available via Git. No firmware is flashed.

The CLI plans six 3600-second playback runs (6 hours of audio, plus join,
PCAP analysis and log collection time). Every phase is independently recorded.
Default input is a paced, independent, simultaneous eight-channel diagnostic
fixture generated at -26 dBFS and boosted by 8 dB (at most -18 dBFS before
the routing matrix). The fixture's periodic amplitude variation is retained.
Use a stereo local Pulse monitor for the optional first phase, or an eight-channel
local Pulse monitor for the other phases, each with -18 dB source trim.
No media URL is fetched by the Lab, and no credentials are stored.

| Phase | Input blocks (1024 frames) | Virtual renderer frames |
|---|---:|---:|
| Reference | 4 | 8192 |
| Multi reference | 4 | 8192 |
| Smaller input | 2 | 8192 |
| Smallest input | 1 | 8192 |
| Smaller virtual queue | 4 | 4096 |
| Reference repeat | 4 | 8192 |

The first reference uses individual stereo-to-mono rotation if a radio monitor
is explicitly specified. Otherwise all phases use the same multichannel source.
The first and last references use the same buffers; with radio rotation enabled,
compare the second and last multi references instead. The stereo rotation
excludes LFE. The multichannel matrix mixes LFE into front L/R and sends center
only to its left output. The Ultra's actual bass-management behavior is not
verified. Heights are logical roles, not native home-theater assignments.

## Run
First ungroup the receivers in WiiM Home and set their volumes to 5% or lower;
leave them unmuted. Load the Lab and Master updates; check the same 4-block
120-second reference before starting unattended. The script only contacts the
authenticated localhost Lab. It rechecks standalone topology and volume
before every phase. With explicit `--lower-volume` it may lower any volume
above 5% once, before the first attempt, after verifying standalone topology; it never raises, unmutes or
restores a volume. Master checks the limit immediately before joining.
During a guarded run the Lab samples reported volume every 15 seconds and
stops on excessive/unreadable volume; this is not an instantaneous hardware
limiter. External volume control should remain untouched during the test.

Example (replace IPs with your registered standalone receivers):
```bash
cd ~/openwiim-lab
.venv/bin/python -m openwiim_lab.night_soak \
  --front 192.168.10.10 --center 192.168.10.11 \
  --surround 192.168.10.12 --height 192.168.10.13 \
  --seconds 120 --steps 2 --run
```
Without `--run` it only prints the plan; without `--seconds` and `--steps`
it runs the full night. Add `--radio-monitor openwiim_radio.monitor` to test
the existing stereo player for the first phase. Use tmux if disconnecting
SSH; the program prompts for the Lab password, or uses OPENWIIM_PASSWORD
if already set. Ctrl-C requests a stop of the current run. A terminal failed phase with a finished summary gets two retries by default
(three total attempts); after exhaustion, the next phase runs. Each attempt
requires fresh standalone topology, inactive Lab and volume checks. Use
`--retries 0` to disable retries or `--retries 1` for one retry. A manual stop,
volume alarm, unsafe identity/topology, missing summary, uncertain API start
or service interruption aborts the sweep instead. A completed run can still
have virtual buffer starvation; retain that result instead of retrying it.
The full sweep exits nonzero if any phase ultimately fails. Six hours is
nominal playback time; all retries could extend playback to 18 hours, plus
analysis and cleanup. No automatic reconnect within a run is implemented.

Allow about 28 GiB free for the six initial bounded captures including a
2 GiB reserve. Before every attempt, available space must cover that capture,
all remaining first attempts and the reserve. Retries that would encroach on
this budget are skipped; raw evidence is never automatically deleted.
All runs appear in the existing Lab audio history. The private
`~/night-soak-results/<timestamp>/night-summary.zip` contains small summaries
comparison JSON and CSV, per-phase outcomes and a summary ZIP per attempt;
PCAPs, individual logs and metadata remain in
`~/openwiim-lab/data/audio-tests/<run-id>/` (or the configured Lab data path).
Send only the summary to share results. Wire hash and timing verification is
not proof of continuous acoustic output. Receiver logs can rotate or omit events.
This is six separate sessions, not one uninterrupted six-hour stream.

## Optional simultaneous local radio or other audio sources
The 8-channel input is a single explicit PulseAudio monitor in the required
order FL FR C LFE SL SR HL HR. aux0 and aux1 represent logical heights.
Create a null sink and remapped virtual inputs under the **same Pulse user**.
These examples create local audio routes; they do not start a player.
```bash
pactl load-module module-null-sink sink_name=openwiim_8ch rate=48000 channels=8 \
  channel_map=front-left,front-right,front-center,lfe,side-left,side-right,aux0,aux1
pactl load-module module-remap-sink sink_name=openwiim_front master=openwiim_8ch \
  channels=2 channel_map=front-left,front-right master_channel_map=front-left,front-right remix=no
pactl load-module module-remap-sink sink_name=openwiim_center master=openwiim_8ch \
  channels=1 channel_map=mono master_channel_map=front-center remix=no
pactl load-module module-remap-sink sink_name=openwiim_surround master=openwiim_8ch \
  channels=2 channel_map=front-left,front-right master_channel_map=side-left,side-right remix=no
pactl load-module module-remap-sink sink_name=openwiim_height master=openwiim_8ch \
  channels=2 channel_map=front-left,front-right master_channel_map=aux0,aux1 remix=no
pactl list sources short
```
Record module IDs for later unloading (remap modules first, master last).
Route your own authorized local players to each sink, e.g.
`mpv --audio-device=pulse/openwiim_front /path/to/your/audio.flac`.
For simultaneous radio use your existing local player(s) with different
selected sources; the radio stations need not be sample-synchronized because
Pulse produces one interleaved timeline, though source stalls/silence are not
independently detected. The LFE channel is silent unless independently fed.
In the Lab select V7 / Live PCM / 8-channel Pulse monitor and enter
`openwiim_8ch.monitor`, rotation off; set the 8 input gains to -18 dB.
For the CLI add `--multichannel-monitor openwiim_8ch.monitor`.
Master refuses a monitor that doesn't advertise the exact channel map.
The virtual sink/remap graph must be verified on the NUC before overnight use.
Offline tests validate command construction and routing; a Pulse daemon could
not be started in the test sandbox. No physical receiver testing performed.
