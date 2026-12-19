#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
int main(int argc, char **argv) {
  @autoreleasepool {
    if (argc != 2)
      return 2;
    NSError *error = nil;
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    NSString *source = [NSString stringWithContentsOfFile:@(argv[1])
                                                 encoding:NSUTF8StringEncoding
                                                    error:&error];
    if (!source || !device)
      return 1;
    id<MTLLibrary> library = [device newLibraryWithSource:source
                                                  options:nil
                                                    error:&error];
    if (!library) {
      NSLog(@"%@", error);
      return 1;
    }
    if (![library newFunctionWithName:@"rails"] ||
        ![library newFunctionWithName:@"edges"])
      return 1;
    NSLog(@"Shader compiled on %@", device.name);
    return 0;
  }
}
