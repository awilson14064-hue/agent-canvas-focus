// Keep a signed macOS process responsible for the chooser and terminal children.
#import <AVFoundation/AVFoundation.h>
#import <Foundation/Foundation.h>

static int microphone(BOOL request) {
    AVAuthorizationStatus status = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio];
    if (request && status == AVAuthorizationStatusNotDetermined) {
        dispatch_semaphore_t done = dispatch_semaphore_create(0);
        [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL granted) {
            dispatch_semaphore_signal(done);
        }];
        dispatch_semaphore_wait(done, DISPATCH_TIME_FOREVER);
        status = [AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio];
    }
    switch (status) {
        case AVAuthorizationStatusAuthorized:
            puts([AVCaptureDevice defaultDeviceWithMediaType:AVMediaTypeAudio] ? "Allowed" : "No input device");
            break;
        case AVAuthorizationStatusDenied: puts("Denied"); break;
        case AVAuthorizationStatusRestricted: puts("Restricted"); break;
        default: puts("Not requested");
    }
    return 0;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc == 2 && !strcmp(argv[1], "--mic-status")) return microphone(NO);
        if (argc == 2 && !strcmp(argv[1], "--mic-request")) return microphone(YES);
        NSString *file = [NSBundle.mainBundle pathForResource:@"FocusRoot" ofType:nil];
        NSString *root = [[NSString stringWithContentsOfFile:file encoding:NSUTF8StringEncoding error:nil]
            stringByTrimmingCharactersInSet:NSCharacterSet.newlineCharacterSet];
        if (!root.length) return 1;
        NSTask *task = [NSTask new];
        task.executableURL = [NSURL fileURLWithPath:[root stringByAppendingPathComponent:@"mac/launch"]];
        task.currentDirectoryURL = [NSURL fileURLWithPath:root];
        NSArray *args = NSProcessInfo.processInfo.arguments;
        task.arguments = [args subarrayWithRange:NSMakeRange(1, args.count - 1)];
        NSError *error = nil;
        if (![task launchAndReturnError:&error]) { NSLog(@"%@", error); return 1; }
        [task waitUntilExit];
        return task.terminationStatus;
    }
}
