// Independent display and GPU timing for check_rails.py --probe.
// No windows, framebuffer capture or terminal reads. Clock values are
// monotonic seconds in the same timebase as CACurrentMediaTime().
#import <CoreGraphics/CoreGraphics.h>
#import <CoreVideo/CoreVideo.h>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <stdatomic.h>

typedef struct {
  double time, host, target;
  int64_t video, refresh;
  int32_t scale;
} Display;
typedef struct {
  double time, encoded, committed, kernelStart, kernelEnd, gpuStart, gpuEnd,
      completed;
  int status;
} Probe;
static double secPerTick;
static Display *display;
static size_t displayCap;
static atomic_size_t nDisplay;
static atomic_bool busy;
static inline double nowSec(void) {
  return CVGetCurrentHostTime() * secPerTick;
}

// Only the display thread appends. Defer formatting and I/O until sampling
// stops.
static CVReturn tick(CVDisplayLinkRef link, const CVTimeStamp *now,
                     const CVTimeStamp *out, CVOptionFlags inFlags,
                     CVOptionFlags *outFlags, void *context) {
  const double t = nowSec();
  size_t i = atomic_load_explicit(&nDisplay, memory_order_relaxed);
  if (i < displayCap) {
    display[i] = (Display){t,
                           now->hostTime * secPerTick,
                           out->hostTime * secPerTick,
                           out->videoTime,
                           out->videoRefreshPeriod,
                           out->videoTimeScale};
    atomic_store_explicit(&nDisplay, i + 1, memory_order_release);
  }
  return kCVReturnSuccess;
}

int main(int argc, char **argv) {
  @autoreleasepool {
    char *end = NULL;
    double seconds = argc == 3 ? strtod(argv[1], &end) : 0;
    if (!(seconds >= 0.1 && seconds <= 3600) || !end || *end) {
      fprintf(stderr, "usage: witness <0.1-3600 seconds> <csv-path or ->\n");
      return 2;
    }
    secPerTick = 1.0 / CVGetHostClockFrequency();
    displayCap = (size_t)(seconds * 300) + 64;
    display = calloc(displayCap, sizeof(Display));
    const size_t cap = (size_t)(seconds * 16) + 32;
    Probe *gpu = calloc(cap, sizeof(Probe));
    __block size_t count = 0;
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    id<MTLCommandQueue> stream =
        [device newCommandQueueWithMaxCommandBufferCount:1];
    id<MTLBuffer> scratch =
        [device newBufferWithLength:4096 options:MTLResourceStorageModePrivate];
    CVDisplayLinkRef link = NULL;
    if (!display || !gpu || !stream || !scratch ||
        CVDisplayLinkCreateWithCGDisplay(CGMainDisplayID(), &link) ||
        CVDisplayLinkSetOutputCallback(link, tick, NULL)) {
      fprintf(stderr, "display link or Metal initialization failed\n");
      return 1;
    }

    dispatch_queue_t worker =
        dispatch_queue_create("witness.probe", DISPATCH_QUEUE_SERIAL);
    dispatch_group_t submitted = dispatch_group_create();
    dispatch_source_t timer =
        dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0, worker);
    dispatch_source_set_event_handler(timer, ^{
      @autoreleasepool {
        if (count >= cap)
          return;
        Probe *r = gpu + count++;
        r->time = nowSec();
        if (atomic_exchange(&busy, true)) {
          r->status = -1; // Previous submission is still in flight.
          return;
        }
        id<MTLCommandBuffer> cmd = [stream commandBuffer];
        id<MTLBlitCommandEncoder> enc = [cmd blitCommandEncoder];
        if (!enc) {
          r->status = -2;
          busy = false;
          return;
        }
        [enc fillBuffer:scratch
                  range:NSMakeRange(0, 4096)
                  value:(uint8_t)count];
        [enc endEncoding];
        dispatch_group_enter(submitted);
        [cmd addCompletedHandler:^(id<MTLCommandBuffer> done) {
          r->completed = nowSec();
          r->kernelStart = done.kernelStartTime;
          r->kernelEnd = done.kernelEndTime;
          r->gpuStart = done.GPUStartTime;
          r->gpuEnd = done.GPUEndTime;
          r->status = done.status;
          busy = false;
          dispatch_group_leave(submitted);
        }];
        r->encoded = nowSec();
        [cmd commit];
        r->committed = nowSec();
      }
    });
    if (CVDisplayLinkStart(link)) {
      fprintf(stderr, "display link did not start\n");
      return 1;
    }
    dispatch_source_set_timer(timer, DISPATCH_TIME_NOW, NSEC_PER_SEC / 15,
                              500000);
    dispatch_resume(timer);
    [NSThread sleepForTimeInterval:seconds];
    dispatch_source_cancel(timer);
    CVDisplayLinkStop(link);
    CVDisplayLinkRelease(link);
    dispatch_sync(worker, ^{
                  });
    if (dispatch_group_wait(
            submitted, dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC))) {
      fprintf(stderr, "Metal probe did not complete within 2 seconds\n");
      return 1;
    }
    FILE *fp = strcmp(argv[2], "-") ? fopen(argv[2], "w") : stdout;
    if (!fp) {
      perror(argv[2]);
      return 1;
    }
    fprintf(fp, "kind,time,host,target,video,scale,refresh,encoded,committed,"
                "kernel_start,kernel_end,gpu_start,gpu_end,completed,status\n");
    size_t n = atomic_load_explicit(&nDisplay, memory_order_acquire);
    for (size_t i = 0, j = 0; i < n || j < count;) {
      if (i < n && (j == count || display[i].time <= gpu[j].time)) {
        Display *d = &display[i++];
        fprintf(fp, "display,%.9f,%.9f,%.9f,%lld,%d,%lld,,,,,,,,\n", d->time,
                d->host, d->target, d->video, d->scale, d->refresh);
      } else {
        Probe *r = &gpu[j++];
        fprintf(fp, "gpu,%.9f,,,,,,%.9f,%.9f,%.9f,%.9f,%.9f,%.9f,%.9f,%d\n",
                r->time, r->encoded, r->committed, r->kernelStart, r->kernelEnd,
                r->gpuStart, r->gpuEnd, r->completed, r->status);
      }
    }
    if (fclose(fp)) {
      perror("csv");
      return 1;
    }
    return !n || !count || n == displayCap || count == cap;
  }
}
