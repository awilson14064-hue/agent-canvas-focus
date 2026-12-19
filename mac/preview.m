// Exercise the same render passes as the live app, using no windows or terminal
// content. Output is raw BGRA at the native main pane size, sampled at 60 Hz.
#import "Rails.m"
int main(int argc, char **argv) {
  @autoreleasepool {
    if (!setup(@"mac/Rails.metal"))
      return 1;
    id<MTLCommandQueue> queue = [device newCommandQueue];
    int frames = argc > 1 ? atoi(argv[1]) : 1;
    int style = argc > 2 ? atoi(argv[2]) : 3;
    int word = argc > 3 ? atoi(argv[3]) : 0;
    int start = argc > 4 ? atoi(argv[4]) : 0;
    int role = argc > 5 ? atoi(argv[5]) : 0;
    if (start < 0 || start > 3600 || role < 0 || role > 2)
      return 2;
    if (style < 0 || style > 3 || word < 0 || word > 7 || frames < 1 ||
        frames > 900)
      return 2;
    NSUInteger w = role ? 1060 : 1740, h = role ? 840 : 1702;
    MTLTextureDescriptor *td = [MTLTextureDescriptor
        texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                     width:w
                                    height:h
                                 mipmapped:NO];
    td.usage = MTLTextureUsageRenderTarget;
    td.storageMode = MTLStorageModePrivate;
    id<MTLTexture> tex = [device newTextureWithDescriptor:td];
    id<MTLBuffer> buf =
        [device newBufferWithLength:w * h * 4
                            options:MTLResourceStorageModeShared];
    float p[NParams] = {w,   h,     0,   1, 0,    1, 0, style, 1, 57, 222,  238,
                        144, 119,   249, 1, 2,    2, 0, 0,     0, 36, 0,    .25,
                        .75, style, 0,   1, word, 0, 0, 0,     0, 1,  -100, 0};
    p[6] = role;
    p[18] = role == 2;
    double total = 0;
    for (int i = 0; i < frames; i++)
      @autoreleasepool {
        p[2] = p[30] = (start + i) / 60.f + 1.6f;
        p[4] = (start + i) / 60.f + 0.37f;
        if (argc > 4 && frames == 1) {
          NSMutableArray *params = [NSMutableArray array];
          for (int j = 0; j < NParams; j++)
            [params addObject:@(p[j])];
          NSData *json = [NSJSONSerialization dataWithJSONObject:params options:0 error:nil];
          fwrite(json.bytes, 1, json.length, stderr);
          fputc('\n', stderr);
        }
        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        encodeScene(cmd, tex, p,
                    MTLClearColorMake(3. / 255, 8. / 255, 17. / 255, 1));
        id<MTLBlitCommandEncoder> blit = [cmd blitCommandEncoder];
        [blit copyFromTexture:tex
                         sourceSlice:0
                         sourceLevel:0
                        sourceOrigin:MTLOriginMake(0, 0, 0)
                          sourceSize:MTLSizeMake(w, h, 1)
                            toBuffer:buf
                   destinationOffset:0
              destinationBytesPerRow:4 * w
            destinationBytesPerImage:w * h * 4];
        [blit endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.error) {
          NSLog(@"%@", cmd.error);
          return 1;
        }
        total += cmd.GPUEndTime - cmd.GPUStartTime;
        if (fwrite(buf.contents, 1, w * h * 4, stdout) != w * h * 4)
          return 1;
      }
    fprintf(stderr, "%d frames. GPU including readback: %.2f ms/frame\n",
            frames, total * 1000 / frames);
  }
  return 0;
}
