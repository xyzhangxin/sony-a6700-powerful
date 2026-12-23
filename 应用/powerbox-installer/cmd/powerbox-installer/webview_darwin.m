#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

extern void goHandleWebMessage(const char *raw);
extern void goOnAppWillTerminate(void);

static WKWebView *g_webView = nil;

@interface PBBridgeDelegate : NSObject <NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate>
@property (nonatomic, strong) NSWindow *window;
@property (nonatomic, copy) NSString *initialTitle;
@property (nonatomic, copy) NSString *initialHTML;
@property (nonatomic, assign) int winWidth;
@property (nonatomic, assign) int winHeight;
@end

@implementation PBBridgeDelegate

- (void)applicationDidFinishLaunching:(NSNotification *)notification {
    [NSApp setActivationPolicy:NSApplicationActivationPolicyRegular];
    NSString *iconPath = [[NSBundle mainBundle] pathForResource:@"AppIcon" ofType:@"icns"];
    if (iconPath != nil) {
        NSImage *appIcon = [[NSImage alloc] initWithContentsOfFile:iconPath];
        if (appIcon != nil) {
            [NSApp setApplicationIconImage:appIcon];
        }
    }

    // Minimal Edit menu so Cmd+C / Cmd+V / Cmd+Q work cleanly in WKWebView.
    NSMenu *menubar = [[NSMenu alloc] init];
    NSMenuItem *appItem = [[NSMenuItem alloc] init];
    [menubar addItem:appItem];
    NSMenu *appMenu = [[NSMenu alloc] init];
    [appMenu addItemWithTitle:@"退出 PowerBox 助手" action:@selector(terminate:) keyEquivalent:@"q"];
    [appItem setSubmenu:appMenu];
    [NSApp setMainMenu:menubar];

    NSRect frame = NSMakeRect(0, 0, self.winWidth, self.winHeight);
    NSUInteger style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable |
                       NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable;
    self.window = [[NSWindow alloc] initWithContentRect:frame
                                              styleMask:style
                                                backing:NSBackingStoreBuffered
                                                  defer:NO];
    [self.window setTitle:self.initialTitle];
    [self.window setContentMinSize:NSMakeSize(440, 336)];
    [self.window center];

    WKWebViewConfiguration *cfg = [[WKWebViewConfiguration alloc] init];
    WKUserContentController *ucc = [[WKUserContentController alloc] init];
    [ucc addScriptMessageHandler:self name:@"pbBridge"];
    cfg.userContentController = ucc;

    WKWebView *wv = [[WKWebView alloc] initWithFrame:[[self.window contentView] bounds] configuration:cfg];
    wv.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    wv.navigationDelegate = self;
    wv.UIDelegate = self;
    g_webView = wv;

    [[self.window contentView] addSubview:wv];
    [wv loadHTMLString:self.initialHTML baseURL:nil];

    [self.window makeKeyAndOrderFront:nil];
    [NSApp activateIgnoringOtherApps:YES];
}

- (void)webView:(WKWebView *)webView runOpenPanelWithParameters:(WKOpenPanelParameters *)parameters
 initiatedByFrame:(WKFrameInfo *)frame completionHandler:(void (^)(NSArray<NSURL *> *))completionHandler {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.canChooseFiles = YES;
    panel.canChooseDirectories = NO;
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection;
    [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse result) {
        completionHandler(result == NSModalResponseOK ? panel.URLs : nil);
    }];
}

- (BOOL)applicationShouldTerminateAfterLastWindowClosed:(NSApplication *)sender {
    return YES;
}

- (void)applicationWillTerminate:(NSNotification *)notification {
    goOnAppWillTerminate();
}

- (void)userContentController:(WKUserContentController *)userContentController
      didReceiveScriptMessage:(WKScriptMessage *)message {
    if (![message.name isEqualToString:@"pbBridge"]) return;
    if (![NSJSONSerialization isValidJSONObject:message.body]) return;
    NSData *data = [NSJSONSerialization dataWithJSONObject:message.body options:0 error:nil];
    if (!data) return;
    NSString *json = [[NSString alloc] initWithData:data encoding:NSUTF8StringEncoding];
    if (json) {
        goHandleWebMessage([json UTF8String]);
    }
}

- (void)webView:(WKWebView *)webView decidePolicyForNavigationAction:(WKNavigationAction *)navigationAction
decisionHandler:(void (^)(WKNavigationActionPolicy))decisionHandler {
    if (navigationAction.navigationType == WKNavigationTypeOther) {
        decisionHandler(WKNavigationActionPolicyAllow);
        return;
    }
    decisionHandler(WKNavigationActionPolicyCancel);
}

@end

void pb_macos_run_window(const char *title, const char *html, int width, int height) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        PBBridgeDelegate *delegate = [[PBBridgeDelegate alloc] init];
        delegate.initialTitle = [NSString stringWithUTF8String:title];
        delegate.initialHTML = [NSString stringWithUTF8String:html];
        delegate.winWidth = width;
        delegate.winHeight = height;
        [NSApp setDelegate:delegate];
        [NSApp run];
    }
}

void pb_macos_eval_js(const char *js) {
    NSString *script = [NSString stringWithUTF8String:js];
    dispatch_async(dispatch_get_main_queue(), ^{
        if (g_webView != nil) {
            [g_webView evaluateJavaScript:script completionHandler:nil];
        }
    });
}
