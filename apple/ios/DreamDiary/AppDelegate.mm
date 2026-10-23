#import "AppDelegate.h"

#import <React/RCTBundleURLProvider.h>
#import <React/RCTLinkingManager.h>

// [本地补丁] 场景连接时先到的 UIWindowScene 与冷启动参数，
// 供根视图工厂就绪后再建窗（见文件末尾 UIScene 补丁段）
@interface AppDelegate ()

@property (nonatomic, strong) UIWindowScene *dd_pendingWindowScene;
@property (nonatomic, strong) NSDictionary *dd_launchOptions;

@end

@implementation AppDelegate

- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)launchOptions
{
  self.moduleName = @"main";

  // You can add your custom initial props in the dictionary below.
  // They will be passed down to the ViewController used by React Native.
  self.initialProps = @{};

  self.dd_launchOptions = launchOptions;

  // [本地补丁] 不让 RN 在此处自动建窗：RN 用 initWithFrame: 建的窗口没有绑定场景，
  // 在 iOS 27 上 UIKit 会拒绝把根视图加进窗口层级（日志：Manually adding the rootViewController's
  // view to the view hierarchy is no longer supported），表现就是启动后全黑屏。
  // 改由 scene:willConnectToSession:options: 用 initWithWindowScene: 建窗。
  self.automaticallyLoadReactNativeWindow = NO;

  BOOL launched = [super application:application didFinishLaunchingWithOptions:launchOptions];

  // [本地补丁] 若场景早于应用启动完成连接，此处根视图工厂才刚就绪，补建一次窗口
  [self dd_attachWindowToScene:self.dd_pendingWindowScene];

  return launched;
}

- (NSURL *)sourceURLForBridge:(RCTBridge *)bridge
{
  return [self bundleURL];
}

- (NSURL *)bundleURL
{
#if DEBUG
  return [[RCTBundleURLProvider sharedSettings] jsBundleURLForBundleRoot:@".expo/.virtual-metro-entry"];
#else
  return [[NSBundle mainBundle] URLForResource:@"main" withExtension:@"jsbundle"];
#endif
}

// Linking API
- (BOOL)application:(UIApplication *)application openURL:(NSURL *)url options:(NSDictionary<UIApplicationOpenURLOptionsKey,id> *)options {
  return [super application:application openURL:url options:options] || [RCTLinkingManager application:application openURL:url options:options];
}

// Universal Links
- (BOOL)application:(UIApplication *)application continueUserActivity:(nonnull NSUserActivity *)userActivity restorationHandler:(nonnull void (^)(NSArray<id<UIUserActivityRestoring>> * _Nullable))restorationHandler {
  BOOL result = [RCTLinkingManager application:application continueUserActivity:userActivity restorationHandler:restorationHandler];
  return [super application:application continueUserActivity:userActivity restorationHandler:restorationHandler] || result;
}

// Explicitly define remote notification delegates to ensure compatibility with some third-party libraries
- (void)application:(UIApplication *)application didRegisterForRemoteNotificationsWithDeviceToken:(NSData *)deviceToken
{
  return [super application:application didRegisterForRemoteNotificationsWithDeviceToken:deviceToken];
}

// Explicitly define remote notification delegates to ensure compatibility with some third-party libraries
- (void)application:(UIApplication *)application didFailToRegisterForRemoteNotificationsWithError:(NSError *)error
{
  return [super application:application didFailToRegisterForRemoteNotificationsWithError:error];
}

// Explicitly define remote notification delegates to ensure compatibility with some third-party libraries
- (void)application:(UIApplication *)application didReceiveRemoteNotification:(NSDictionary *)userInfo fetchCompletionHandler:(void (^)(UIBackgroundFetchResult))completionHandler
{
  return [super application:application didReceiveRemoteNotification:userInfo fetchCompletionHandler:completionHandler];
}

#pragma mark - [本地补丁] UIScene 场景生命周期

// Xcode 27 / iOS 27 SDK 起，UIKit 要求 App 采用 UIScene 场景生命周期，否则启动即失败：
// "UIScene life cycle is required for apps built with this SDK"。
// RCTAppDelegate 已声明 UISceneDelegate 一致性，但只实现了 windowScene:didUpdateCoordinateSpace:…，
// 没有实现 scene:willConnectToSession:options:，因此由 AppDelegate 补齐
// （Info.plist 的 UIApplicationSceneManifest 已把 UISceneDelegateClassName 指向 AppDelegate）。
- (void)scene:(UIWindowScene *)scene
    willConnectToSession:(UISceneSession *)session
                 options:(UISceneConnectionOptions *)connectionOptions
{
  AppDelegate *appDelegate = [self dd_realAppDelegate];
  [appDelegate dd_attachWindowToScene:scene];

  // 场景生命周期下，冷启动携带的 URL 不会进 application:openURL:options:，这里补转一次
  if (connectionOptions.URLContexts.count > 0) {
    [appDelegate scene:scene openURLContexts:connectionOptions.URLContexts];
  }
}

// 运行期打开 URL（自定义 scheme / 通用链接）时回调，转交给 RCTLinkingManager
- (void)scene:(UIScene *)scene openURLContexts:(NSSet<UIOpenURLContext *> *)URLContexts
{
  for (UIOpenURLContext *context in URLContexts) {
    [RCTLinkingManager application:UIApplication.sharedApplication
                           openURL:context.URL
                           options:@{}];
  }
}

// 运行期通用链接回调，转交给 RCTLinkingManager
- (void)scene:(UIScene *)scene continueUserActivity:(NSUserActivity *)userActivity
{
  [RCTLinkingManager application:UIApplication.sharedApplication
            continueUserActivity:userActivity
              restorationHandler:^(NSArray<id<UIUserActivityRestoring>> *restorableObjects){
              }];
}

// 真正持有 RN 窗口的 AppDelegate 实例，即 main.m 传给 UIApplicationMain 的那个。
// 若 UIKit 依据 UISceneDelegateClassName 新建了另一个 AppDelegate 实例充当场景委托，
// 这里也能找回原实例，保证窗口被挂载到正确的对象上。
- (AppDelegate *)dd_realAppDelegate
{
  id delegate = UIApplication.sharedApplication.delegate;
  return [delegate isKindOfClass:[AppDelegate class]] ? (AppDelegate *)delegate : self;
}

// 在场景上建立并挂载 RN 窗口。
// 关键点：必须用 initWithWindowScene: 创建窗口，UIKit 才会自己把根视图控制器的视图加进窗口层级；
// 若用 initWithFrame: 建出未绑定场景的窗口，iOS 27 会拒绝挂载（日志见 didFinishLaunchingWithOptions）。
- (void)dd_attachWindowToScene:(UIWindowScene *)scene
{
  if (scene == nil) {
    return;
  }
  // 幂等：场景回调与启动结束各会调一次，只处理第一次
  if (self.window != nil && self.window.windowScene == scene) {
    return;
  }
  if (self.rootViewFactory == nil) {
    // 场景回调早于 application:didFinishLaunchingWithOptions:，根视图工厂还没建好，
    // 先记下场景，等启动结束时再补建窗口
    self.dd_pendingWindowScene = scene;
    return;
  }

  UIView *rootView = [self.rootViewFactory viewWithModuleName:self.moduleName
                                            initialProperties:self.initialProps
                                                launchOptions:self.dd_launchOptions];
  UIWindow *window = [[UIWindow alloc] initWithWindowScene:scene];
  UIViewController *rootViewController = [self createRootViewController];
  [self setRootView:rootView toRootViewController:rootViewController];
  window.rootViewController = rootViewController;

  scene.delegate = self;
  self.window = window;
  [window makeKeyAndVisible];
}

@end
