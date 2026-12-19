#import <simd/simd.h>
#import <Cocoa/Cocoa.h>
#import <Metal/Metal.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/runtime.h>
#import <stdatomic.h>

// One render pass per window. The controller sends appearance and clocks only.
enum { NParams = 36, Batch = 120 };
static id<MTLDevice> device;

static id<MTLRenderPipelineState> edgePS, fieldPS, phiPS, letterPS;
static id<MTLTexture> atlas;
static vector_float4 inkBounds;

// The alpha channel carries distance and detail data. Only the RGB mask
// contributes to Beam and Checkers. Keep one texel of bilinear padding.
static vector_float4 visibleInk(const uint32_t *pixels) {
  int left = 2048, top = 1024, right = 0, bottom = 0;
  for (int y = 0; y < 1024; ++y) {
    for (int x = 0; x < 2048; ++x) {
      if ((pixels[y * 2048 + x] & 0xffffffu) == 0)
        continue;
      left = MIN(left, x);
      right = MAX(right, x + 1);
      top = MIN(top, y);
      bottom = MAX(bottom, y + 1);
    }
  }
  if (right <= left)
    return (vector_float4){0, 0, 1, 1};
  return (vector_float4){MAX(0, left - 1) / 2048.f, MAX(0, top - 1) / 1024.f,
                         MIN(2048, right + 1) / 2048.f,
                         MIN(1024, bottom + 1) / 1024.f};
}
static dispatch_queue_t telemetry;
static char tag;

static id<MTLRenderPipelineState> makePipeline(id<MTLLibrary> lib, NSString *vs,
                                               NSString *fs) {
  MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
  desc.vertexFunction = [lib newFunctionWithName:vs];
  desc.fragmentFunction = [lib newFunctionWithName:fs];
  if (!desc.vertexFunction || !desc.fragmentFunction)
    return nil;
  MTLRenderPipelineColorAttachmentDescriptor *color = desc.colorAttachments[0];
  color.pixelFormat = MTLPixelFormatBGRA8Unorm;
  color.blendingEnabled = YES;
  color.sourceRGBBlendFactor = color.sourceAlphaBlendFactor = MTLBlendFactorOne;
  color.destinationRGBBlendFactor = color.destinationAlphaBlendFactor =
      MTLBlendFactorOneMinusSourceAlpha;
  NSError *err = nil;
  id<MTLRenderPipelineState> result =
      [device newRenderPipelineStateWithDescriptor:desc error:&err];
  if (!result)
    NSLog(@"Focus pipeline %@: %@", vs, err);
  return result;
}
static BOOL setup(NSString *file) {
  device = MTLCreateSystemDefaultDevice();
  if (!device)
    return NO;
  NSString *dir = file.stringByDeletingLastPathComponent;
  NSMutableString *src = [NSMutableString string];
  NSError *err = nil;
  for (NSString *name in @[
         file.lastPathComponent, @"Phi.metal", @"Field.metal", @"Letters.metal"
       ]) {
    NSString *code = [NSString
        stringWithContentsOfFile:[dir stringByAppendingPathComponent:name]
                        encoding:NSUTF8StringEncoding
                           error:&err];
    if (!code)
      return NO;
    [src appendFormat:@"%@\n", code];
  }
  id<MTLLibrary> lib = [device newLibraryWithSource:src options:nil error:&err];
  if (!lib) {
    NSLog(@"Focus Metal: %@", err);
    return NO;
  }
  edgePS = makePipeline(lib, @"edges", @"rails");
  phiPS = makePipeline(lib, @"phiVertex", @"phiInk");
  fieldPS = makePipeline(lib, @"fieldVertex", @"fieldInk");
  letterPS = makePipeline(lib, @"lettersVertex", @"lettersInk");
  if (!edgePS || !fieldPS || !phiPS || !letterPS)
    return NO;
  NSData *image = [NSData
      dataWithContentsOfFile:[dir
                                 stringByAppendingPathComponent:@"Letters.rgba"]
                     options:NSDataReadingMappedIfSafe
                       error:nil];
  if (image.length != 2048 * 1024 * 4)
    return NO;
  MTLTextureDescriptor *d = [MTLTextureDescriptor
      texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                   width:2048
                                  height:1024
                               mipmapped:NO];
  d.usage = MTLTextureUsageShaderRead;
  atlas = [device newTextureWithDescriptor:d];
  if (!atlas)
    return NO;
  inkBounds = visibleInk(image.bytes);
  [atlas replaceRegion:MTLRegionMake2D(0, 0, 2048, 1024)
           mipmapLevel:0
             withBytes:image.bytes
           bytesPerRow:8192];
  telemetry = dispatch_queue_create("focus.timestamps", DISPATCH_QUEUE_SERIAL);
  return YES;
}

// Pipeline compilation may take seconds on a cold driver cache. Never hold
// the terminal event loop or delay the controller while loading the atlas.
static int readiness(NSString *file) {
  static dispatch_once_t once;
  static atomic_int state;
  static double start;
  dispatch_once(&once, ^{
    start = CACurrentMediaTime();
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
      @autoreleasepool {
        state = setup(file) ? 1 : -1;
      }
    });
  });
  int result = atomic_load(&state);
  if (!result && CACurrentMediaTime() - start > 10)
    return -1;
  return result;
}
static void encodeScene(id<MTLCommandBuffer> cmd, id<MTLTexture> target,
                        float *p, MTLClearColor clear) {
  MTLRenderPassDescriptor *pass =
      [MTLRenderPassDescriptor renderPassDescriptor];
  pass.colorAttachments[0].texture = target;
  pass.colorAttachments[0].loadAction = MTLLoadActionClear;
  pass.colorAttachments[0].storeAction = MTLStoreActionStore;
  pass.colorAttachments[0].clearColor = clear;
  p[0] = target.width;
  p[1] = target.height;
  id<MTLRenderCommandEncoder> enc =
      [cmd renderCommandEncoderWithDescriptor:pass];
  const size_t bytes = NParams * sizeof(float);
  if (p[32] < 2) {
    float t = p[2];
    if (p[32] == 1)
      p[2] = 0;
    BOOL phi = p[25] == 3;
    [enc setRenderPipelineState:phi ? phiPS : fieldPS];
    [enc setVertexBytes:p length:bytes atIndex:0];
    [enc setFragmentBytes:p length:bytes atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle
            vertexStart:0
            vertexCount:6
          instanceCount:phi ? 2048 : 1024];
    p[2] = t;
  }
  [enc setVertexBytes:p length:bytes atIndex:0];
  [enc setFragmentBytes:p length:bytes atIndex:0];
  if (p[28] != 7) {
    [enc setRenderPipelineState:letterPS];
    [enc setVertexBytes:&inkBounds length:sizeof(inkBounds) atIndex:1];
    [enc setFragmentTexture:atlas atIndex:0];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle
            vertexStart:0
            vertexCount:6
          instanceCount:p[29] == 0 ? 1 : 30];
  }
  [enc setRenderPipelineState:edgePS];
  [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:24];
  [enc endEncoding];
}

// CAMetalDisplayLink supplies a ready drawable. Never wait for a surface or
// enqueue a recursive redraw on Kitty's event loop. Each link is independent.
// The run loop sleeps until Core Animation delivers a frame. A single thread
// serves the three links independently of terminal parsing and font loading.
static NSThread *displayThread;
static NSThread *drawingThread(void) {
  static dispatch_once_t once;
  dispatch_once(&once, ^{
    displayThread = [[NSThread alloc] initWithBlock:^{
      @autoreleasepool {
        NSRunLoop *loop = NSRunLoop.currentRunLoop;
        [loop addPort:[NSPort port] forMode:NSDefaultRunLoopMode];
        while (!NSThread.currentThread.cancelled)
          @autoreleasepool {
            [loop runMode:NSDefaultRunLoopMode beforeDate:NSDate.distantFuture];
          }
      }
    }];
    displayThread.name = @"Focus presentations";
    displayThread.qualityOfService = NSQualityOfServiceUserInteractive;
    [displayThread start];
  });
  return displayThread;
}

API_AVAILABLE(macos(14.0))
@interface FocusRailView : NSView <CAMetalDisplayLinkDelegate> {
@public
  CAMetalLayer *surface;
  id<MTLCommandQueue> submissions;
  CAMetalDisplayLink *link;
  float inputs[NParams];
  double anchor;
  _Atomic(double) heartbeat, started;
  atomic_bool active, closed;
  _Atomic(double) presented;
  atomic_int pending;
  atomic_bool failed;
  BOOL asleep, locked;
  NSString *stats;
  NSMutableArray *profile;
  double times[Batch];
  int count;
}
@end

@implementation FocusRailView
- (NSView *)hitTest:(NSPoint)point {
  return nil;
}
- (BOOL)isOpaque {
  return NO;
}
- (void)attach:(NSWindow *)win {
  if (getenv("FOCUS_PROFILE"))
    profile = [NSMutableArray arrayWithCapacity:Batch];
  // Metal synchronizes presentation on its submission thread. Give each
  // link its own queue so a slow present cannot hold up the other panes.
  submissions = [device newCommandQueueWithMaxCommandBufferCount:3];
  surface = [CAMetalLayer layer];
  surface.device = device;
  surface.opaque = NO;
  surface.pixelFormat = MTLPixelFormatBGRA8Unorm;
  surface.maximumDrawableCount = 3;
  surface.allowsNextDrawableTimeout = YES;
  [self.layer addSublayer:surface];
  link = [[CAMetalDisplayLink alloc] initWithMetalLayer:surface];
  link.delegate = self;
  link.preferredFrameRateRange = CAFrameRateRangeMake(30, 60, 60);
  link.preferredFrameLatency = 2;
  link.paused = YES;
  [self performSelector:@selector(install)
               onThread:drawingThread()
             withObject:nil
          waitUntilDone:NO];
  NSNotificationCenter *app = NSNotificationCenter.defaultCenter;
  [app addObserver:self
          selector:@selector(close:)
              name:NSWindowWillCloseNotification
            object:win];
  [app addObserver:self
          selector:@selector(checkVisibility:)
              name:NSWindowDidChangeOcclusionStateNotification
            object:win];
  [app addObserver:self
          selector:@selector(suspend:)
              name:NSApplicationDidChangeScreenParametersNotification
            object:nil];
  NSNotificationCenter *system = NSWorkspace.sharedWorkspace.notificationCenter;
  for (NSString *name in @[
         NSWorkspaceScreensDidSleepNotification,
         NSWorkspaceSessionDidResignActiveNotification,
         NSWorkspaceScreensDidWakeNotification,
         NSWorkspaceSessionDidBecomeActiveNotification
       ])
    [system addObserver:self selector:@selector(suspend:) name:name object:nil];
}
- (void)install {
  [link addToRunLoop:NSRunLoop.currentRunLoop forMode:NSDefaultRunLoopMode];
}
- (void)applyState {
  if (closed) {
    [link invalidate];
    link = nil;
  } else {
    link.paused = !active;
  }
}
- (void)setDrawing:(BOOL)enabled {
  if (active == enabled && !closed)
    return;
  if (enabled)
    started = CACurrentMediaTime();
  active = enabled;
  if (enabled) {
    dispatch_async(telemetry, ^{
      self->count = 0;
    });
  }
  [self performSelector:@selector(applyState)
               onThread:drawingThread()
             withObject:nil
          waitUntilDone:NO];
}
- (void)close:(NSNotification *)note {
  closed = true;
  [self setDrawing:NO];
  [NSNotificationCenter.defaultCenter removeObserver:self];
  [NSWorkspace.sharedWorkspace.notificationCenter removeObserver:self];
  NSWindow *win = self.window;
  [self removeFromSuperview];
  if (win)
    objc_setAssociatedObject(win, &tag, nil, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
}
- (BOOL)visible {
  NSWindow *win = self.window;
  return !asleep && !locked && win.screen && win.visible && !win.miniaturized &&
         (win.occlusionState & NSWindowOcclusionStateVisible);
}
- (void)checkVisibility:(NSNotification *)n {
  if (![self visible])
    [self setDrawing:NO];
}
- (void)suspend:(NSNotification *)n {
  if ([n.name isEqual:NSWorkspaceScreensDidSleepNotification])
    asleep = YES;
  if ([n.name isEqual:NSWorkspaceScreensDidWakeNotification])
    asleep = NO;
  if ([n.name isEqual:NSWorkspaceSessionDidResignActiveNotification])
    locked = YES;
  if ([n.name isEqual:NSWorkspaceSessionDidBecomeActiveNotification])
    locked = NO;
  [self setDrawing:NO]; // Only a fresh controller heartbeat can restart this
                        // link.
}
// Executed only on the serial telemetry queue, away from AppKit and Metal.
- (void)record:(double)stamp {
  if (count && stamp <= times[count - 1])
    return;
  times[count++] = stamp;
  if (count < Batch)
    return;
  NSMutableArray *list = [NSMutableArray arrayWithCapacity:Batch];
  for (int i = 0; i < Batch; i++)
    [list addObject:@(times[i])];
  NSData *data = [NSJSONSerialization dataWithJSONObject:list
                                                 options:0
                                                   error:nil];
  [data writeToFile:stats atomically:YES];
  count = 0;
}
- (BOOL)stalled:(double)now {
  if (active &&
      now - MAX(atomic_load(&started), atomic_load(&presented)) > 1.25)
    failed = true;
  return failed;
}
- (void)metalDisplayLink:(CAMetalDisplayLink *)sender
             needsUpdate:(CAMetalDisplayLinkUpdate *)update {
  double now = CACurrentMediaTime();
  if (!active || closed || now - heartbeat > 2.25 || [self stalled:now]) {
    active = false;
    sender.paused = YES;
    return;
  }
  if (pending >= 2)
    return;
  id<CAMetalDrawable> drawable = update.drawable;
  if (!drawable)
    return;
  float p[NParams];
  double dt;
  @synchronized(self) {
    memcpy(p, inputs, sizeof(p));
    dt = update.targetPresentationTimestamp - anchor;
  }
  p[2] += dt * p[3];
  p[4] += dt * p[5];
  p[30] += dt * p[33];
  id<MTLCommandBuffer> cmd = [submissions commandBuffer];
  if (!cmd) {
    failed = true;
    sender.paused = YES;
    return;
  }
  encodeScene(cmd, drawable.texture, p, MTLClearColorMake(0, 0, 0, 0));
  [drawable addPresentedHandler:^(id<MTLDrawable> d) {
    double stamp = d.presentedTime;
    if (stamp <= 0)
      return;
    atomic_store(&self->presented, stamp);
    dispatch_async(telemetry, ^{
      [self record:stamp];
    });
  }];
  double encoded = CACurrentMediaTime(),
         target = update.targetPresentationTimestamp;
  pending++;
  [cmd addCompletedHandler:^(id<MTLCommandBuffer> buffer) {
    if (buffer.status == MTLCommandBufferStatusError)
      self->failed = true;
    self->pending--;
    if (self->profile) {
      double start = buffer.GPUStartTime, end = buffer.GPUEndTime;
      double kernel = buffer.kernelStartTime, submitted = buffer.kernelEndTime;
      dispatch_async(telemetry, ^{
        // Opt-in timing only. The last batch replaces the previous sample.
        [self->profile addObject:@[
          @(now), @(encoded), @(start), @(end), @(kernel), @(submitted),
          @(target)
        ]];
        if (self->profile.count >= Batch) {
          NSData *data = [NSJSONSerialization dataWithJSONObject:self->profile
                                                         options:0
                                                           error:nil];
          [data writeToFile:[self->stats stringByAppendingString:@".gpu"]
                 atomically:YES];
          [self->profile removeAllObjects];
        }
      });
    }
  }];
  [cmd presentDrawable:drawable];
  [cmd commit];
  if (!p[33]) {
    active = false;
    sender.paused = YES;
  }
}
@end

int focusRails(int number, const char *shader, const char *path, float *p) {
  if (@available(macOS 14.0, *)) {
    if (![NSThread isMainThread])
      return 0;
    NSWindow *win = [NSApp windowWithWindowNumber:number];
    if (!win)
      return 0;
    FocusRailView *v = objc_getAssociatedObject(win, &tag);
    if (!p[0]) {
      [v close:nil];
      return 1;
    }
    int status = readiness(@(shader));
    if (status <= 0)
      return status == 0 ? 2 : 0;
    if (!v) {
      v = [[FocusRailView alloc] initWithFrame:win.contentView.bounds];
      v.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
      v.wantsLayer = YES;
      v->stats = @(path);
      [win.contentView addSubview:v];
      [v attach:win];
      objc_setAssociatedObject(win, &tag, v, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
    double now = CACurrentMediaTime();
    if (![v visible] || v.bounds.size.width < 96 || v.bounds.size.height < 96) {
      [v setDrawing:NO];
      return 1;
    }
    if ([v stalled:now])
      return 0;
    CGFloat scale = win.backingScaleFactor;
    CAMetalLayer *layer = v->surface;
    BOOL resized = !CGRectEqualToRect(layer.frame, v.bounds) ||
                   layer.contentsScale != scale;
    if (resized) {
      [CATransaction begin];
      [CATransaction setDisableActions:YES];
      layer.contentsScale = scale;
      layer.frame = v.bounds;
      layer.drawableSize = CGSizeMake(round(v.bounds.size.width * scale),
                                      round(v.bounds.size.height * scale));
      [CATransaction commit];
    }
    v->heartbeat = now;
    @synchronized(v) {
      v->anchor = now - p[20];
      // Sample age is timing metadata, never a visual change. Still frames
      // are redrawn only when appearance or window geometry has changed.
      p[20] = 0;
      if (!p[33] && !resized && memcmp(v->inputs, p, sizeof(v->inputs)) == 0)
        return 1;
      memcpy(v->inputs, p, sizeof(v->inputs));
    }
    [v setDrawing:YES];
    return 1;
  }
  return 0;
}
