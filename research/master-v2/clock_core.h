#ifndef MASTER_V2_CLOCK_CORE_H
#define MASTER_V2_CLOCK_CORE_H
/* Integer monotonic sample-clock accounting. No guest-specific dependencies.
 * fraction is the numerator remainder in units of 1/1e9 of a frame.
 * A virtual device cannot consume samples that haven't been queued. */
static int mv2_consume(unsigned *queued, unsigned *fraction,
                       unsigned rate, unsigned long long elapsed_ns)
{
    if (!rate || *fraction >= 1000000000U)
        return -1;
    if (!elapsed_ns)
        return 0;
    /* Cap the calculation before multiplication. The caller's queue capacity
       is at most 8192 frames, i.e. less than a second at both supported rates. */
    if (elapsed_ns >= 1000000000ULL && *queued <= rate) {
        *queued = 0;
        *fraction = 0;
        return 0;
    }
    if (elapsed_ns > 1000000000ULL)
        return -1;
    unsigned long long total = elapsed_ns * rate + *fraction;
    unsigned long long consumed = total / 1000000000ULL;
    if (consumed >= *queued) {
        *queued = 0;
        *fraction = 0;
    } else {
        *queued -= (unsigned)consumed;
        *fraction = (unsigned)(total % 1000000000ULL);
    }
    return 0;
}
#endif
