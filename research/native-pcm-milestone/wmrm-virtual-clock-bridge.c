#define RATE 44100U
#define CAPACITY 2048U

struct timespec {
    long tv_sec;
    long tv_nsec;
};

extern int clock_gettime(int, struct timespec *);
extern int usleep(unsigned int);
extern int write(int, const void *, unsigned int);
extern int snprintf(char *, unsigned int, const char *, ...);

static struct timespec last;
static unsigned queued;
static unsigned fraction;
static unsigned writes;
static unsigned active;
static unsigned init_count;
static int bridge_fd = -1;

extern int open(const char *, int, ...);

static volatile int lock;

static void acquire(void)
{
    while (__sync_lock_test_and_set(&lock, 1))
        usleep(1000);
}

static void release(void)
{
    __sync_lock_release(&lock);
}

static int drain(void)
{
    struct timespec now;

    if (clock_gettime(1, &now) != 0)
        return -1;

    long sec = now.tv_sec - last.tv_sec;

    if (sec < 0 || sec > 1) {
        queued = 0;
        fraction = 0;
        last = now;
        return 0;
    }

    long us = sec * 1000000L
        + now.tv_nsec / 1000
        - last.tv_nsec / 1000;

    last = now;

    if (us <= 0)
        return 0;

    if (us >= 50000) {
        queued = 0;
        fraction = 0;
        return 0;
    }

    unsigned elapsed = (unsigned)us * RATE + fraction;
    unsigned consumed = elapsed / 1000000U;

    fraction = elapsed % 1000000U;

    if (consumed >= queued) {
        queued = 0;
        fraction = 0;
    } else {
        queued -= consumed;
    }

    return 0;
}

int v_init(unsigned a, unsigned b, unsigned c,
           unsigned d, unsigned e, unsigned *capacity)
{
    acquire();

    if (clock_gettime(1, &last) != 0) {
        release();
        return -1;
    }

    queued = 0;
    fraction = 0;
    writes = 0;
    active = 1;
    init_count++;


    if (capacity)
        *capacity = CAPACITY;

    release();

    static const char msg[] = "VIRTUAL PCM CLOCK INIT OK\n";
    write(1, msg, sizeof(msg) - 1);

    return 0;
}

int v_close(void *ctx)
{
    acquire();
    active = 0;
    queued = 0;
    release();
    return 0;
}

int v_write(void *ctx, const void *data, unsigned frames)
{
    unsigned remaining = frames;
    unsigned retries = 0;

    while (remaining) {
        acquire();

        if (!active || drain() != 0) {
            release();
            return -1;
        }

        unsigned available = CAPACITY - queued;
        unsigned n = remaining < available
                   ? remaining : available;

        queued += n;
        remaining -= n;
        release();

        if (remaining) {
            if (++retries > 1000)
                return -1;
            usleep(2000);
        }
    }

    acquire();
    unsigned index = ++writes;
    unsigned delay = queued;
    release();

    if (index <= 10 || index % 100 == 0) {
        char msg[128];
        int n = snprintf(msg, sizeof(msg),
            "VPCM write=%u frames=%u queued=%u\n",
            index, frames, delay);

        if (n > 0 && n < sizeof(msg))
            write(1, msg, n);
    }


    if (init_count >= 2 && data && frames <= 8192) {
        if (bridge_fd < 0) {
            bridge_fd = open("/pcm-bridge/audio.fifo", 1);

            if (bridge_fd < 0)
                return -1;

            static const char ok[] =
                "NATIVE PCM BRIDGE CONNECTED\\n";

            write(1, ok, sizeof(ok) - 1);
        }

        const char *p = data;
        unsigned remaining_bytes = frames * 4;

        while (remaining_bytes) {
            int n = write(bridge_fd, p, remaining_bytes);

            if (n <= 0)
                return -1;

            p += n;
            remaining_bytes -= n;
        }
    }

    return frames;
}

int v_status(void *ctx, unsigned *delay, unsigned *available)
{
    acquire();
    int result = drain();

    if (delay)
        *delay = queued;

    if (available)
        *available = CAPACITY - queued;

    release();

    return result == 0 ? 1 : 0;
}
