/* Appended to the existing guest renderer source. Only accepted frame
 * counts and elapsed monotonic time are emitted, never PCM bytes. */
static unsigned long long mv2_frames, mv2_first_frames;
static unsigned mv2_input_writes;
static struct timespec mv2_origin;
static unsigned mv2_clock_failed;

static void mv2_emit(const char *event)
{
    struct timespec now;
    if (clock_gettime(1, &now) != 0) {
        mv2_clock_failed++;
        return;
    }
    long long delta = ((long long)now.tv_sec - mv2_origin.tv_sec)
                      * 1000000000LL + now.tv_nsec - mv2_origin.tv_nsec;
    char msg[256];
    int n = snprintf(msg, sizeof(msg),
        "MV2_INPUT %s writes=%u frames=%llu first_frames=%llu elapsed_ns=%lld clock_errors=%u\n",
        event, mv2_input_writes, mv2_frames, mv2_first_frames,
        delta, mv2_clock_failed);
    if (n > 0 && n < (int)sizeof(msg))
        write(1, msg, (unsigned)n);
}

void mv2_note(unsigned bytes)
{
    if ((bytes & 3) || !bytes) {
        mv2_clock_failed++;
        return;
    }
    mv2_frames += bytes / 4;
    ++mv2_input_writes;
    if (mv2_input_writes == 1) {
        mv2_first_frames = mv2_frames;
        if (clock_gettime(1, &mv2_origin) != 0) {
            mv2_clock_failed++;
            return;
        }
    }
    if (mv2_input_writes == 1 || mv2_input_writes % 100 == 0)
        mv2_emit("sample");
}

void mv2_report(void)
{
    /* Emitted before the final renderer drain; this is the sample-input
       clock, not the receiver's PTS or acoustic playback clock. */
    if (mv2_input_writes)
        mv2_emit("final");
}
